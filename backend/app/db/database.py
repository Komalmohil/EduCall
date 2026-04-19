"""MongoDB connection management (Motor)."""

from __future__ import annotations

import hashlib
import logging
from datetime import datetime
from typing import AsyncGenerator, Optional

from motor.motor_asyncio import AsyncIOMotorClient, AsyncIOMotorDatabase
from pymongo import ASCENDING

from app.config import settings

logger = logging.getLogger(__name__)

_client: Optional[AsyncIOMotorClient] = None


def get_mongo_client() -> AsyncIOMotorClient:
    global _client
    if _client is None:
        uri = getattr(settings, "mongodb_uri", None)
        if not uri:
            # Local fallback so the app can run without external MongoDB.
            # Uses an async Motor-compatible in-memory Mongo mock.
            from mongomock_motor import AsyncMongoMockClient

            logger.warning("MONGODB_URI not set; using in-memory Mongo mock fallback.")
            _client = AsyncMongoMockClient()
        else:
            # Default PyMongo serverSelectionTimeoutMS is 30s — unreachable Atlas/VPN issues
            # block uvicorn startup and every request; keep login/dev feedback fast.
            _client = AsyncIOMotorClient(
                uri,
                serverSelectionTimeoutMS=5000,
                connectTimeoutMS=5000,
                socketTimeoutMS=20000,
            )
    return _client


def get_mongo_db() -> AsyncIOMotorDatabase:
    client = get_mongo_client()
    db_name = getattr(settings, "mongodb_db", None) or "educall"
    return client[db_name]


async def init_db() -> None:
    """Initialize MongoDB indexes and seed baseline data."""
    db = get_mongo_db()

    # Core indexes (grow as we refactor features)
    await db["admin_users"].create_index([("email", ASCENDING)], unique=True)
    try:
        await db["human_agents"].create_index([("email", ASCENDING)], unique=True)
    except Exception:
        pass
    await db["leads"].create_index([("created_at", ASCENDING)])
    await db["leads"].create_index([("phone", ASCENDING)])
    await db["leads"].create_index([("email", ASCENDING)])
    await db["conversations"].create_index([("session_id", ASCENDING)], unique=True)
    await db["conversations"].create_index([("created_at", ASCENDING)])
    await db["conversations"].create_index([("admin_id", ASCENDING)])
    await db["knowledge_bases"].create_index([("admin_id", ASCENDING)])
    await db["call_recordings"].create_index([("admin_id", ASCENDING)])
    await db["call_recordings"].create_index([("conversation_id", ASCENDING)])
    await db["messages"].create_index([("conversation_id", ASCENDING), ("created_at", ASCENDING)])
    await db["bots"].create_index([("created_at", ASCENDING)])
    await db["knowledge_chunks"].create_index([("knowledge_base_id", ASCENDING), ("created_at", ASCENDING)])
    # URL KB (no-OpenAI) indexes
    await db["url_kb_pages"].create_index([("url", ASCENDING)], unique=True)
    await db["url_kb_chunks"].create_index([("source", ASCENDING), ("url", ASCENDING), ("chunk_index", ASCENDING)])
    # Basic text search index (Mongo will use this when available)
    try:
        await db["url_kb_chunks"].create_index([("content", "text")])
    except Exception:
        # Some Mongo deployments restrict text indexes; fallback to regex scans in code.
        pass

    # Seed default admin if none exist
    existing = await db["admin_users"].find_one({"email": "admin@example.com"}, projection={"_id": 1})
    if not existing:
        default_password = "Admin@123"
        password_hash = hashlib.sha256(default_password.encode()).hexdigest()
        now = datetime.utcnow()
        await db["admin_users"].insert_one(
            {
                "id": "admin-default",
                "name": "Default Admin",
                "email": "admin@example.com",
                "password_hash": password_hash,
                "created_at": now,
                "updated_at": now,
            }
        )
        logger.info(
            "Seeded default admin: %s (password: %s). Change after first login.",
            "admin@example.com",
            default_password,
        )


async def get_db() -> AsyncGenerator[AsyncIOMotorDatabase, None]:
    """FastAPI dependency that yields the Mongo database handle."""
    yield get_mongo_db()
