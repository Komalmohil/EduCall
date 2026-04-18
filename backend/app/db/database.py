"""Database connection and session management."""

import logging
import os

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine, async_sessionmaker
from sqlalchemy.orm import declarative_base

from app.config import settings

logger = logging.getLogger(__name__)

# Handle different database types
database_url = settings.database_url

if database_url.startswith("postgresql://"):
    # Convert postgresql:// to postgresql+asyncpg://
    database_url = database_url.replace("postgresql://", "postgresql+asyncpg://")
elif database_url.startswith("sqlite:///"):
    # Resolve relative SQLite path against backend app dir (not cwd) so the same DB
    # is used whether uvicorn is run from project root or backend/
    path = database_url.replace("sqlite:///", "").strip("/")
    if path.startswith("./"):
        path = path[2:]
    if path and not path.startswith("/") and ":" not in path[:2]:
        # Path is relative: resolve against directory containing app/ (backend)
        backend_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
        path = os.path.join(backend_dir, path)
        database_url = "sqlite:///" + path
    database_url = database_url.replace("sqlite:///", "sqlite+aiosqlite:///")

engine = create_async_engine(
    database_url,
    echo=False,
    future=True,
    pool_pre_ping=("postgresql" in database_url),
    connect_args={"check_same_thread": False} if "sqlite" in database_url else {},
)

AsyncSessionLocal = async_sessionmaker(
    engine,
    class_=AsyncSession,
    expire_on_commit=False,
)

Base = declarative_base()


async def init_db():
    """Initialize database tables."""
    async with engine.begin() as conn:
        # Import all models to register them
        from app.models import lead, conversation, knowledge, bot, agent  # noqa
        from app.models import lead_qualifying_criteria  # noqa
        from app.models import admin_user  # noqa
        from app.models import admin_twilio_credentials  # noqa
        from app.models import google_calendar_app_settings  # noqa
        from app.models import admin_google_calendar_credentials  # noqa
        from app.models import booking  # noqa
        from app.models import app_setting  # noqa
        from app.models import webhook_integration  # noqa
        await conn.run_sync(Base.metadata.create_all)

    # Add rule_type and lead_field to lead_qualifying_criteria if missing (e.g. existing DBs)
    try:
        async with engine.begin() as conn:
            if "postgresql" in database_url:
                await conn.execute(text("""
                DO $$
                BEGIN
                  IF NOT EXISTS (SELECT 1 FROM information_schema.columns WHERE table_schema = current_schema() AND table_name = 'lead_qualifying_criteria' AND column_name = 'rule_type') THEN
                    ALTER TABLE lead_qualifying_criteria ADD COLUMN rule_type VARCHAR(50);
                  END IF;
                  IF NOT EXISTS (SELECT 1 FROM information_schema.columns WHERE table_schema = current_schema() AND table_name = 'lead_qualifying_criteria' AND column_name = 'lead_field') THEN
                    ALTER TABLE lead_qualifying_criteria ADD COLUMN lead_field VARCHAR(255);
                  END IF;
                END $$;
                """))
            elif "sqlite" in database_url:
                try:
                    await conn.execute(text("ALTER TABLE lead_qualifying_criteria ADD COLUMN rule_type VARCHAR(50)"))
                except Exception:
                    pass
                try:
                    await conn.execute(text("ALTER TABLE lead_qualifying_criteria ADD COLUMN lead_field VARCHAR(255)"))
                except Exception:
                    pass
    except Exception as e:
        logger.warning("Optional migration for lead_qualifying_criteria columns skipped: %s", e)

    # Add is_qualified_lead to leads if missing (e.g. existing DBs created before this column was added)
    try:
        async with engine.begin() as conn:
            if "postgresql" in database_url:
                await conn.execute(text("""
                DO $$
                BEGIN
                  IF NOT EXISTS (SELECT 1 FROM information_schema.columns WHERE table_schema = current_schema() AND table_name = 'leads' AND column_name = 'is_qualified_lead') THEN
                    ALTER TABLE leads ADD COLUMN is_qualified_lead VARCHAR(10);
                  END IF;
                END $$;
                """))
            elif "sqlite" in database_url:
                try:
                    await conn.execute(text("ALTER TABLE leads ADD COLUMN is_qualified_lead VARCHAR(10)"))
                except Exception:
                    pass
    except Exception as e:
        logger.warning("Optional migration for leads.is_qualified_lead skipped: %s", e)

    # Add booking_slot_start to leads if missing (for calendar view)
    try:
        async with engine.begin() as conn:
            if "postgresql" in database_url:
                await conn.execute(text("""
                DO $$
                BEGIN
                  IF NOT EXISTS (SELECT 1 FROM information_schema.columns WHERE table_schema = current_schema() AND table_name = 'leads' AND column_name = 'booking_slot_start') THEN
                    ALTER TABLE leads ADD COLUMN booking_slot_start TIMESTAMP;
                  END IF;
                END $$;
                """))
            elif "sqlite" in database_url:
                try:
                    await conn.execute(text("ALTER TABLE leads ADD COLUMN booking_slot_start DATETIME"))
                except Exception:
                    pass
    except Exception as e:
        logger.warning("Optional migration for leads.booking_slot_start skipped: %s", e)

    # Create bookings table if missing (e.g. after drop or first deploy), then ensure all columns exist
    try:
        async with engine.begin() as conn:
            if "postgresql" in database_url:
                await conn.execute(text("""
                DO $$
                BEGIN
                  IF NOT EXISTS (SELECT 1 FROM information_schema.tables WHERE table_schema = 'public' AND table_name = 'bookings') THEN
                    CREATE TABLE public.bookings (
                      id VARCHAR(36) PRIMARY KEY,
                      lead_id VARCHAR(36) REFERENCES leads(id),
                      admin_id VARCHAR(36) REFERENCES admin_users(id),
                      name VARCHAR(255) NOT NULL,
                      email VARCHAR(255) NOT NULL,
                      phone VARCHAR(50),
                      booking_slot_start TIMESTAMP NOT NULL,
                      scheduled_date DATE,
                      scheduled_time TIME,
                      duration_minutes INTEGER DEFAULT 60,
                      source VARCHAR(50) NOT NULL,
                      status VARCHAR(20) DEFAULT 'confirmed',
                      booking_link TEXT,
                      created_at TIMESTAMP,
                      updated_at TIMESTAMP
                    );
                    RETURN;
                  END IF;
                END $$;
                """))
            elif "sqlite" in database_url:
                await conn.execute(text("""
                CREATE TABLE IF NOT EXISTS bookings (
                  id VARCHAR(36) PRIMARY KEY,
                  lead_id VARCHAR(36),
                  admin_id VARCHAR(36),
                  name VARCHAR(255) NOT NULL,
                  email VARCHAR(255) NOT NULL,
                  phone VARCHAR(50),
                  booking_slot_start DATETIME NOT NULL,
                  scheduled_date DATE,
                  scheduled_time TIME,
                  duration_minutes INTEGER DEFAULT 60,
                  source VARCHAR(50) NOT NULL,
                  status VARCHAR(20) DEFAULT 'confirmed',
                  booking_link TEXT,
                  created_at DATETIME,
                  updated_at DATETIME
                )
                """))
    except Exception as e:
        logger.warning("Optional create bookings table skipped: %s", e)

    # Ensure bookings table has all columns (fixes DBs where table was created with old/minimal schema)
    try:
        async with engine.begin() as conn:
            if "postgresql" in database_url:
                await conn.execute(text("""
                DO $$
                BEGIN
                  IF NOT EXISTS (SELECT 1 FROM information_schema.tables WHERE table_schema = 'public' AND table_name = 'bookings') THEN
                    RETURN;
                  END IF;
                  IF NOT EXISTS (SELECT 1 FROM information_schema.columns WHERE table_schema = current_schema() AND table_name = 'bookings' AND column_name = 'lead_id') THEN
                    ALTER TABLE bookings ADD COLUMN lead_id VARCHAR(36) REFERENCES leads(id);
                  END IF;
                  IF NOT EXISTS (SELECT 1 FROM information_schema.columns WHERE table_schema = current_schema() AND table_name = 'bookings' AND column_name = 'admin_id') THEN
                    ALTER TABLE bookings ADD COLUMN admin_id VARCHAR(36) REFERENCES admin_users(id);
                  END IF;
                  IF NOT EXISTS (SELECT 1 FROM information_schema.columns WHERE table_schema = current_schema() AND table_name = 'bookings' AND column_name = 'name') THEN
                    ALTER TABLE bookings ADD COLUMN name VARCHAR(255);
                  END IF;
                  IF NOT EXISTS (SELECT 1 FROM information_schema.columns WHERE table_schema = current_schema() AND table_name = 'bookings' AND column_name = 'email') THEN
                    ALTER TABLE bookings ADD COLUMN email VARCHAR(255);
                  END IF;
                  IF NOT EXISTS (SELECT 1 FROM information_schema.columns WHERE table_schema = current_schema() AND table_name = 'bookings' AND column_name = 'phone') THEN
                    ALTER TABLE bookings ADD COLUMN phone VARCHAR(50);
                  END IF;
                  IF NOT EXISTS (SELECT 1 FROM information_schema.columns WHERE table_schema = current_schema() AND table_name = 'bookings' AND column_name = 'booking_slot_start') THEN
                    ALTER TABLE bookings ADD COLUMN booking_slot_start TIMESTAMP;
                  END IF;
                  IF NOT EXISTS (SELECT 1 FROM information_schema.columns WHERE table_schema = current_schema() AND table_name = 'bookings' AND column_name = 'duration_minutes') THEN
                    ALTER TABLE bookings ADD COLUMN duration_minutes INTEGER DEFAULT 60;
                  END IF;
                  IF NOT EXISTS (SELECT 1 FROM information_schema.columns WHERE table_schema = current_schema() AND table_name = 'bookings' AND column_name = 'source') THEN
                    ALTER TABLE bookings ADD COLUMN source VARCHAR(50);
                  END IF;
                  IF NOT EXISTS (SELECT 1 FROM information_schema.columns WHERE table_schema = current_schema() AND table_name = 'bookings' AND column_name = 'status') THEN
                    ALTER TABLE bookings ADD COLUMN status VARCHAR(20) DEFAULT 'confirmed';
                  END IF;
                  IF NOT EXISTS (SELECT 1 FROM information_schema.columns WHERE table_schema = current_schema() AND table_name = 'bookings' AND column_name = 'booking_link') THEN
                    ALTER TABLE bookings ADD COLUMN booking_link TEXT;
                  END IF;
                  IF NOT EXISTS (SELECT 1 FROM information_schema.columns WHERE table_schema = current_schema() AND table_name = 'bookings' AND column_name = 'created_at') THEN
                    ALTER TABLE bookings ADD COLUMN created_at TIMESTAMP;
                  END IF;
                  IF NOT EXISTS (SELECT 1 FROM information_schema.columns WHERE table_schema = current_schema() AND table_name = 'bookings' AND column_name = 'updated_at') THEN
                    ALTER TABLE bookings ADD COLUMN updated_at TIMESTAMP;
                  END IF;
                  IF NOT EXISTS (SELECT 1 FROM information_schema.columns WHERE table_schema = current_schema() AND table_name = 'bookings' AND column_name = 'scheduled_date') THEN
                    ALTER TABLE bookings ADD COLUMN scheduled_date DATE;
                  END IF;
                  IF EXISTS (SELECT 1 FROM information_schema.columns WHERE table_schema = current_schema() AND table_name = 'bookings' AND column_name = 'scheduled_date') THEN
                    ALTER TABLE bookings ALTER COLUMN scheduled_date DROP NOT NULL;
                  END IF;
                  IF NOT EXISTS (SELECT 1 FROM information_schema.columns WHERE table_schema = current_schema() AND table_name = 'bookings' AND column_name = 'scheduled_time') THEN
                    ALTER TABLE bookings ADD COLUMN scheduled_time TIME;
                  END IF;
                  IF EXISTS (SELECT 1 FROM information_schema.columns WHERE table_schema = current_schema() AND table_name = 'bookings' AND column_name = 'scheduled_time') THEN
                    ALTER TABLE bookings ALTER COLUMN scheduled_time DROP NOT NULL;
                  END IF;
                END $$;
                """))
            elif "sqlite" in database_url:
                for col_sql in [
                    "ALTER TABLE bookings ADD COLUMN lead_id VARCHAR(36)",
                    "ALTER TABLE bookings ADD COLUMN admin_id VARCHAR(36)",
                    "ALTER TABLE bookings ADD COLUMN name VARCHAR(255)",
                    "ALTER TABLE bookings ADD COLUMN email VARCHAR(255)",
                    "ALTER TABLE bookings ADD COLUMN phone VARCHAR(50)",
                    "ALTER TABLE bookings ADD COLUMN booking_slot_start DATETIME",
                    "ALTER TABLE bookings ADD COLUMN duration_minutes INTEGER DEFAULT 60",
                    "ALTER TABLE bookings ADD COLUMN source VARCHAR(50)",
                    "ALTER TABLE bookings ADD COLUMN status VARCHAR(20) DEFAULT 'confirmed'",
                    "ALTER TABLE bookings ADD COLUMN booking_link TEXT",
                    "ALTER TABLE bookings ADD COLUMN created_at DATETIME",
                    "ALTER TABLE bookings ADD COLUMN updated_at DATETIME",
                    "ALTER TABLE bookings ADD COLUMN scheduled_date DATE",
                    "ALTER TABLE bookings ADD COLUMN scheduled_time TIME",
                ]:
                    try:
                        await conn.execute(text(col_sql))
                    except Exception:
                        pass
    except Exception as e:
        logger.warning("Optional migration for bookings columns skipped: %s", e)

    # Add QUEUED, WAITING, CALLING to lead status enum (PostgreSQL). SQLAlchemy sends enum *names* (uppercase).
    # To check: SELECT enumlabel FROM pg_enum WHERE enumtypid = (SELECT oid FROM pg_type WHERE typname = 'leadstatus') ORDER BY enumsortorder;
    try:
        async with engine.begin() as conn:
            if "postgresql" in database_url:
                for val in ("QUEUED", "WAITING", "CALLING"):
                    await conn.execute(text(f"ALTER TYPE leadstatus ADD VALUE IF NOT EXISTS '{val}'"))
    except Exception as e:
        logger.warning("Optional migration for leadstatus enum (QUEUED/WAITING/CALLING) skipped: %s", e)

    # Add caller_phone to conversations (for Twilio inbound caller number used in voice booking)
    try:
        async with engine.begin() as conn:
            if "postgresql" in database_url:
                await conn.execute(text("""
                DO $$
                BEGIN
                  IF NOT EXISTS (SELECT 1 FROM information_schema.columns WHERE table_schema = current_schema() AND table_name = 'conversations' AND column_name = 'caller_phone') THEN
                    ALTER TABLE conversations ADD COLUMN caller_phone VARCHAR(50);
                  END IF;
                END $$;
                """))
            elif "sqlite" in database_url:
                try:
                    await conn.execute(text("ALTER TABLE conversations ADD COLUMN caller_phone VARCHAR(50)"))
                except Exception:
                    pass
    except Exception as e:
        logger.warning("Optional migration for conversations.caller_phone skipped: %s", e)

    # Seed default admin if no admins exist (preserve current data / first-time setup)
    try:
        from app.models.admin_user import AdminUser
        import hashlib

        async with AsyncSessionLocal() as session:
            from sqlalchemy import select, func
            count_result = await session.execute(select(func.count(AdminUser.id)))
            if (count_result.scalar() or 0) == 0:
                default_email = "admin@example.com"
                default_password = "Admin@123"
                default_name = "Default Admin"
                password_hash = hashlib.sha256(default_password.encode()).hexdigest()
                default_admin = AdminUser(
                    name=default_name,
                    email=default_email,
                    password_hash=password_hash,
                )
                session.add(default_admin)
                await session.commit()
                logger.info(
                    "Seeded default admin: %s (password: %s). Change after first login.",
                    default_email,
                    default_password,
                )
    except Exception as e:
        logger.warning("Default admin seed skipped: %s", e)

    # Multi-tenant: add admin_id to tables if missing, then backfill existing rows with default admin
    try:
        from app.models.admin_user import AdminUser
        tables_columns = [
            ("bots", "admin_id"),
            ("leads", "admin_id"),
            ("human_agents", "admin_id"),
            ("conversations", "admin_id"),
            ("knowledge_bases", "admin_id"),
            ("lead_qualifying_criteria", "admin_id"),
            ("bookings", "admin_id"),
        ]
        async with AsyncSessionLocal() as session:
            default_admin_result = await session.execute(
                text("SELECT id FROM admin_users WHERE email = :email"),
                {"email": "admin@example.com"}
            )
            default_admin_id_val = default_admin_result.scalar()
            default_admin_id = str(default_admin_id_val) if default_admin_id_val else None

        if not default_admin_id:
            logger.warning("Multi-tenant migration skipped: no default admin found")
        else:
            async with engine.begin() as conn:
                for table, col in tables_columns:
                    if "postgresql" in database_url:
                        check = await conn.execute(text("""
                            SELECT 1 FROM information_schema.columns
                            WHERE table_schema = current_schema() AND table_name = :t AND column_name = :c
                        """), {"t": table, "c": col})
                        if check.scalar() is None:
                            await conn.execute(text(f'ALTER TABLE {table} ADD COLUMN {col} VARCHAR(36) REFERENCES admin_users(id)'))
                    elif "sqlite" in database_url:
                        try:
                            await conn.execute(text(f"ALTER TABLE {table} ADD COLUMN {col} VARCHAR(36)"))
                        except Exception:
                            pass
                for table, col in tables_columns:
                    await conn.execute(
                        text(f"UPDATE {table} SET {col} = :aid WHERE {col} IS NULL"),
                        {"aid": default_admin_id}
                    )
            logger.info("Multi-tenant migration: admin_id added and backfilled for default admin")
    except Exception as e:
        logger.warning("Multi-tenant admin_id migration skipped: %s", e)

    # Ensure webhook_integrations table has all expected columns (for existing DBs created before this feature)
    try:
        async with engine.begin() as conn:
            if "postgresql" in database_url:
                await conn.execute(text("""
                DO $$
                BEGIN
                  -- Table is created by create_all above; this block only adds missing columns
                  -- in case the table was created with an older schema.
                  IF NOT EXISTS (SELECT 1 FROM information_schema.columns WHERE table_schema = current_schema() AND table_name = 'webhook_integrations' AND column_name = 'description') THEN
                    ALTER TABLE webhook_integrations ADD COLUMN description TEXT;
                  END IF;
                  IF NOT EXISTS (SELECT 1 FROM information_schema.columns WHERE table_schema = current_schema() AND table_name = 'webhook_integrations' AND column_name = 'last_received_at') THEN
                    ALTER TABLE webhook_integrations ADD COLUMN last_received_at TIMESTAMP;
                  END IF;
                  IF NOT EXISTS (SELECT 1 FROM information_schema.columns WHERE table_schema = current_schema() AND table_name = 'webhook_integrations' AND column_name = 'total_received') THEN
                    ALTER TABLE webhook_integrations ADD COLUMN total_received INTEGER DEFAULT 0;
                  END IF;
                END $$;
                """))
            elif "sqlite" in database_url:
                for col_sql in [
                    "ALTER TABLE webhook_integrations ADD COLUMN description TEXT",
                    "ALTER TABLE webhook_integrations ADD COLUMN last_received_at DATETIME",
                    "ALTER TABLE webhook_integrations ADD COLUMN total_received INTEGER DEFAULT 0",
                ]:
                    try:
                        await conn.execute(text(col_sql))
                    except Exception:
                        pass
    except Exception as e:
        logger.warning("Optional migration for webhook_integrations columns skipped: %s", e)


async def get_db() -> AsyncSession:
    """Dependency for getting database sessions."""
    async with AsyncSessionLocal() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise
        finally:
            await session.close()
