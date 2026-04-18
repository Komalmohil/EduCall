"""DB-backed settings service.

At startup, `load_db_settings_into_config(settings)` reads every row from
`app_settings` and writes it onto the live `settings` object, so all existing
`settings.twilio_account_sid` etc. references continue to work unchanged.

When admin saves via PUT /api/admin/settings-keys, `save_settings_to_db` writes
to the DB *and* updates the live `settings` object immediately — no restart needed.

Sensitive keys (API keys, tokens, passwords) are Fernet-encrypted at rest.
Encryption key is derived from SETTINGS_ENCRYPTION_KEY env var, falling back to
the app's SECRET_KEY so it works out-of-the-box without extra configuration.
"""

import base64
import hashlib
import logging
import os
from datetime import datetime
from typing import Any, Dict, Optional

logger = logging.getLogger(__name__)

# ─── Key classification ───────────────────────────────────────────────────────

# Maps settings key → environment variable name.
# SDK clients (OpenAI, Groq, etc.) fall back to env vars when api_key=None,
# so we must also unset the env var for any key not present in the DB.
SETTINGS_TO_ENVVAR: dict = {
    "openai_api_key": "OPENAI_API_KEY",
    "groq_api_key": "GROQ_API_KEY",
    "deepgram_api_key": "DEEPGRAM_API_KEY",
    "elevenlabs_api_key": "ELEVENLABS_API_KEY",
    "smallest_ai_api_key": "SMALLEST_AI_API_KEY",
    "twilio_account_sid": "TWILIO_ACCOUNT_SID",
    "twilio_auth_token": "TWILIO_AUTH_TOKEN",
    "twilio_phone_number": "TWILIO_PHONE_NUMBER",
    "calendly_api_key": "CALENDLY_API_KEY",
    "smtp_password": "SMTP_PASSWORD",
}

# These are encrypted in the DB
SENSITIVE_KEYS = {
    "openai_api_key",
    "deepgram_api_key",
    "elevenlabs_api_key",
    "groq_api_key",
    "smallest_ai_api_key",
    "twilio_account_sid",
    "twilio_auth_token",
    "calendly_api_key",
    "smtp_password",
}

# All keys the admin UI can read/write
MANAGED_KEYS = {
    # API keys — credentials only; provider/model selection stays in .env
    "openai_api_key",
    "deepgram_api_key",
    "elevenlabs_api_key",
    "groq_api_key",
    "smallest_ai_api_key",
    # Twilio
    "twilio_account_sid",
    "twilio_auth_token",
    "twilio_phone_number",
    "manager_phone_number",
    # Calendly
    "calendly_api_key",
    "calendly_event_type_uri",
    # Email / SMTP
    "smtp_host",
    "smtp_port",
    "smtp_user",
    "smtp_password",
    "from_email",
    "manager_email",
    # Outbound / business hours
    "business_hours_start",
    "business_hours_end",
    "outbound_call_delay_seconds",
    "outbound_max_retries",
    "outbound_retry_interval_minutes",
    # NOTE: voice_llm_provider, tts_provider, voice_groq_model, smallest_ai_voice_id,
    # elevenlabs_voice_id are intentionally NOT here — they are infrastructure/provider
    # selection settings controlled via .env, not credentials.
}

# These must be cast to int when applied to settings
INT_KEYS = {
    "smtp_port",
    "business_hours_start",
    "business_hours_end",
    "outbound_call_delay_seconds",
    "outbound_max_retries",
    "outbound_retry_interval_minutes",
}

# ─── Encryption helpers ───────────────────────────────────────────────────────

_fernet = None


def _get_fernet():
    global _fernet
    if _fernet is not None:
        return _fernet
    try:
        from cryptography.fernet import Fernet

        raw_key = os.environ.get("SETTINGS_ENCRYPTION_KEY", "").strip()
        if not raw_key:
            # Derive deterministically from the app secret key (always available)
            from app.config import settings as _s
            raw_key = _s.secret_key

        # Fernet requires exactly 32 URL-safe base64-encoded bytes
        key_bytes = hashlib.sha256(raw_key.encode()).digest()
        fernet_key = base64.urlsafe_b64encode(key_bytes)
        _fernet = Fernet(fernet_key)
        return _fernet
    except Exception as exc:
        logger.warning("AppSettings: Fernet unavailable (%s) — storing plain text", exc)
        return None


def _encrypt(value: str) -> str:
    f = _get_fernet()
    return f.encrypt(value.encode()).decode() if f else value


def _decrypt(value: str) -> str:
    f = _get_fernet()
    if not f:
        return value
    try:
        return f.decrypt(value.encode()).decode()
    except Exception:
        # Stored before encryption was enabled — return as-is
        return value


# ─── Apply a value to the live settings object ────────────────────────────────

def _apply_to_settings(settings_obj: Any, key: str, value: str) -> None:
    """Write `value` onto the live settings singleton with proper type coercion."""
    if value is None or str(value).strip() == "":
        return
    try:
        coerced: Any = int(value) if key in INT_KEYS else value
        object.__setattr__(settings_obj, key, coerced)
    except Exception as exc:
        logger.warning("AppSettings: could not apply %s=%r: %s", key, value, exc)


# ─── Public API ───────────────────────────────────────────────────────────────

async def load_db_settings_into_config(settings_obj: Any) -> None:
    """Called once at startup: enforce DB as the sole source for all managed keys.

    For every key in MANAGED_KEYS:
      - If a row exists in DB → apply that value (decrypted if sensitive).
      - If NO row in DB → set the field to None/0, ignoring any env var value.

    This ensures users must configure credentials via the admin console.
    Your own .env credentials are never used for managed keys.
    Infrastructure-only keys (DATABASE_URL, SECRET_KEY, etc.) are untouched.
    """
    try:
        from sqlalchemy import select
        from app.db.database import AsyncSessionLocal
        from app.models.app_setting import AppSetting

        async with AsyncSessionLocal() as db:
            rows = (await db.execute(select(AppSetting))).scalars().all()

        db_keys = {row.key: row.value for row in rows if row.value is not None}

        # Step 1: apply DB values and set corresponding env vars so SDK fallbacks work.
        for key, raw in db_keys.items():
            plain = _decrypt(raw) if key in SENSITIVE_KEYS else raw
            _apply_to_settings(settings_obj, key, plain)
            # Sync env var so SDK clients that read os.environ directly also get the value
            env_var = SETTINGS_TO_ENVVAR.get(key)
            if env_var and plain:
                os.environ[env_var] = plain

        # Step 2: clear every managed key that is NOT in the DB.
        # Also unset the env var — otherwise SDK clients (OpenAI, Groq, etc.)
        # fall back to reading the env var when api_key=None, bypassing isolation.
        for key in MANAGED_KEYS:
            if key not in db_keys:
                default: Any = 0 if key in INT_KEYS else None
                try:
                    object.__setattr__(settings_obj, key, default)
                except Exception:
                    pass
                env_var = SETTINGS_TO_ENVVAR.get(key)
                if env_var:
                    os.environ.pop(env_var, None)

        logger.info(
            "AppSettings: %d/%d managed key(s) active (from DB). "
            "Keys not in DB are cleared (settings + env vars) — env var credentials are ignored.",
            len(db_keys),
            len(MANAGED_KEYS),
        )
    except Exception as exc:
        logger.warning("AppSettings: could not load from DB (first boot?): %s", exc)


async def save_settings_to_db(data: Dict[str, Any]) -> None:
    """Persist submitted settings to DB and hot-reload the live settings object."""
    from sqlalchemy import select
    from app.db.database import AsyncSessionLocal
    from app.models.app_setting import AppSetting
    from app.config import settings

    async with AsyncSessionLocal() as db:
        for key, value in data.items():
            if key not in MANAGED_KEYS:
                continue
            str_value = str(value).strip() if value is not None else ""
            if not str_value:
                continue
            # Skip if the user left the masked placeholder unchanged (e.g. "sk-***abcd")
            if "***" in str_value:
                continue

            stored = _encrypt(str_value) if key in SENSITIVE_KEYS else str_value

            result = await db.execute(select(AppSetting).where(AppSetting.key == key))
            row = result.scalar_one_or_none()
            if row:
                row.value = stored
                row.updated_at = datetime.utcnow()
            else:
                db.add(AppSetting(key=key, value=stored, updated_at=datetime.utcnow()))

            # Hot-reload: update live settings AND env var immediately
            _apply_to_settings(settings, key, str_value)
            env_var = SETTINGS_TO_ENVVAR.get(key)
            if env_var:
                os.environ[env_var] = str_value

        await db.commit()


def get_missing_voice_keys() -> list[str]:
    """Return a list of human-readable names for required keys that are not configured.

    Called before placing or answering a voice call so the system can refuse
    to proceed and tell the admin exactly what to fill in the settings console.

    Required keys depend on which providers are active (read from live settings):
      - Voice LLM : groq_api_key  (if VOICE_LLM_PROVIDER=groq)
                    openai_api_key (if VOICE_LLM_PROVIDER=openai)
      - TTS       : smallest_ai_api_key (if TTS_PROVIDER=smallest)
                    elevenlabs_api_key  (if TTS_PROVIDER=elevenlabs)
                    openai_api_key      (if TTS_PROVIDER=openai)
      - OpenAI is also needed for embeddings / RAG regardless of provider choice.
    """
    from app.config import settings as _s

    missing: list[str] = []

    # OpenAI is always needed (embeddings + possible TTS/LLM fallback)
    if not getattr(_s, "openai_api_key", None):
        missing.append("OpenAI API Key")

    # Voice LLM
    llm_provider = (getattr(_s, "voice_llm_provider", "openai") or "openai").lower()
    if llm_provider == "groq" and not getattr(_s, "groq_api_key", None):
        missing.append("Groq API Key (required — VOICE_LLM_PROVIDER=groq)")

    # TTS
    tts_provider = (getattr(_s, "tts_provider", "openai") or "openai").lower()
    if tts_provider == "smallest" and not getattr(_s, "smallest_ai_api_key", None):
        missing.append("Smallest.ai API Key (required — TTS_PROVIDER=smallest)")
    elif tts_provider == "elevenlabs" and not getattr(_s, "elevenlabs_api_key", None):
        missing.append("ElevenLabs API Key (required — TTS_PROVIDER=elevenlabs)")

    return missing


async def get_db_settings_plain() -> Dict[str, Optional[str]]:
    """Return all DB-stored settings as decrypted strings (for GET masking)."""
    try:
        from sqlalchemy import select
        from app.db.database import AsyncSessionLocal
        from app.models.app_setting import AppSetting

        async with AsyncSessionLocal() as db:
            rows = (await db.execute(select(AppSetting))).scalars().all()

        return {
            row.key: (_decrypt(row.value) if row.key in SENSITIVE_KEYS else row.value)
            for row in rows
            if row.value is not None
        }
    except Exception:
        return {}
