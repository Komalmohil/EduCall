"""Redis-backed cache for RAG context, chat response, optional TTS audio, and optional full-KB preload. Improves speed on cache hits."""

import base64
import hashlib
import json
import logging
import re
from typing import Any, Dict, List, Optional

from app.config import settings

logger = logging.getLogger(__name__)

# Lazy singleton Redis client; None if disabled or connection failed
_redis_client = None
_redis_available: Optional[bool] = None

PREFIX_RAG = "rag:v1:"
PREFIX_RESPONSE = "resp:v1:"
PREFIX_AUDIO = "audio:v1:"
PREFIX_KB_PRELOAD = "kb_preload:v1:"


def _get_client():
    """Return async Redis client or None if Redis is disabled/unavailable."""
    global _redis_client, _redis_available
    if _redis_available is False:
        return None
    if _redis_client is not None:
        return _redis_client
    url = (getattr(settings, "redis_url", None) or "").strip()
    if not url:
        _redis_available = False
        return None
    try:
        from redis.asyncio import Redis

        _redis_client = Redis.from_url(
            url,
            decode_responses=True,
            socket_connect_timeout=2,
        )
        _redis_available = True
        return _redis_client
    except Exception as e:
        logger.debug("Redis not available (RAG/response cache disabled): %s", e)
        _redis_available = False
        return None


def is_redis_available() -> bool:
    """Return True if Redis is configured and reachable (used for RAG/response cache)."""
    return _get_client() is not None


def _make_rag_key(knowledge_base_ids: Optional[List[str]], query: str, last_assistant_snippet: Optional[str]) -> str:
    """Stable cache key for RAG context: kb ids + normalized query + last assistant snippet."""
    kb_part = ",".join(sorted((knowledge_base_ids or [])))
    last_snippet = (last_assistant_snippet or "").strip()[:280]
    raw = f"{kb_part}|{query}|{last_snippet}"
    h = hashlib.sha256(raw.encode("utf-8")).hexdigest()[:32]
    return f"{PREFIX_RAG}{h}"


def _normalize_message_for_cache(user_message: str) -> str:
    """Normalize user message for response/audio cache key so repeats hit cache (e.g. 'How can I?' vs 'how can i')."""
    msg = (user_message or "").strip().lower()
    msg = re.sub(r"[?!.,;:]+$", "", msg)  # strip trailing punctuation
    return " ".join(msg.split())  # collapse spaces


def _make_response_key(bot_id: Optional[str], user_message: str) -> str:
    """Stable cache key for chat response: bot_id + normalized user message."""
    bot = (bot_id or "").strip()
    msg = _normalize_message_for_cache(user_message)
    raw = f"{bot}|{msg}"
    h = hashlib.sha256(raw.encode("utf-8")).hexdigest()[:32]
    return f"{PREFIX_RESPONSE}{h}"


async def get_rag_cached(
    knowledge_base_ids: Optional[List[str]],
    query: str,
    last_assistant_content: Optional[str],
) -> Optional[str]:
    """
    Return cached RAG context if Redis is enabled and entry exists.
    Key is derived from kb ids, query, and last assistant snippet.
    """
    if not getattr(settings, "redis_rag_cache_enabled", True):
        return None
    client = _get_client()
    if not client:
        return None
    key = _make_rag_key(knowledge_base_ids, query, last_assistant_content)
    try:
        value = await client.get(key)
        if value is not None and logger.isEnabledFor(logging.INFO):
            logger.info("RAG cache hit query=%r", (query or "")[:60])
        return value
    except Exception as e:
        logger.debug("Redis get_rag_cached failed: %s", e)
        return None


async def set_rag_cached(
    knowledge_base_ids: Optional[List[str]],
    query: str,
    last_assistant_content: Optional[str],
    context: str,
) -> None:
    """Store RAG context in Redis with configured TTL. No-op if Redis disabled or set fails."""
    if not getattr(settings, "redis_rag_cache_enabled", True) or not context:
        return
    client = _get_client()
    if not client:
        return
    key = _make_rag_key(knowledge_base_ids, query, last_assistant_content)
    ttl = getattr(settings, "redis_rag_cache_ttl_seconds", 300)
    try:
        await client.set(key, context, ex=ttl)
    except Exception as e:
        logger.debug("Redis set_rag_cached failed: %s", e)


async def get_response_cached(bot_id: Optional[str], user_message: str) -> Optional[str]:
    """Return cached chat response if Redis is enabled and entry exists."""
    if not getattr(settings, "redis_response_cache_enabled", False):
        return None
    client = _get_client()
    if not client:
        return None
    key = _make_response_key(bot_id, user_message)
    try:
        value = await client.get(key)
        if value is not None and logger.isEnabledFor(logging.INFO):
            logger.info("Response cache hit query=%r", (user_message or "")[:60])
        return value
    except Exception as e:
        logger.debug("Redis get_response_cached failed: %s", e)
        return None


async def set_response_cached(bot_id: Optional[str], user_message: str, response: str) -> None:
    """Store chat response in Redis with configured TTL. No-op if disabled or set fails."""
    if not getattr(settings, "redis_response_cache_enabled", False) or not response:
        return
    client = _get_client()
    if not client:
        return
    key = _make_response_key(bot_id, user_message)
    ttl = getattr(settings, "redis_response_cache_ttl_seconds", 180)
    try:
        await client.set(key, response, ex=ttl)
    except Exception as e:
        logger.debug("Redis set_response_cached failed: %s", e)


def _make_audio_key(bot_id: Optional[str], user_message: str) -> str:
    """Stable cache key for TTS audio: bot_id + normalized user message (same normalization as response cache)."""
    bot = (bot_id or "").strip()
    msg = _normalize_message_for_cache(user_message)
    raw = f"{bot}|{msg}"
    h = hashlib.sha256(raw.encode("utf-8")).hexdigest()[:32]
    return f"{PREFIX_AUDIO}{h}"


async def get_audio_cached(bot_id: Optional[str], user_message: str) -> Optional[bytes]:
    """Return cached mulaw audio bytes if Redis is enabled and entry exists. Instant playback for repeated questions."""
    if not getattr(settings, "redis_audio_cache_enabled", False):
        return None
    client = _get_client()
    if not client:
        return None
    key = _make_audio_key(bot_id, user_message)
    try:
        value = await client.get(key)
        if value is not None:
            try:
                return base64.b64decode(value)
            except Exception:
                return None
        return None
    except Exception as e:
        logger.debug("Redis get_audio_cached failed: %s", e)
        return None


async def set_audio_cached(bot_id: Optional[str], user_message: str, audio_mulaw: bytes) -> None:
    """Store mulaw audio in Redis (base64) with configured TTL. No-op if disabled or set fails."""
    if not getattr(settings, "redis_audio_cache_enabled", False) or not audio_mulaw:
        return
    client = _get_client()
    if not client:
        return
    key = _make_audio_key(bot_id, user_message)
    ttl = getattr(settings, "redis_audio_cache_ttl_seconds", 600)
    try:
        await client.set(key, base64.b64encode(audio_mulaw).decode("ascii"), ex=ttl)
    except Exception as e:
        logger.debug("Redis set_audio_cached failed: %s", e)


def _make_kb_preload_key(knowledge_base_ids: List[str]) -> str:
    """Stable cache key for full KB preload: sorted kb ids."""
    kb_part = ",".join(sorted((knowledge_base_ids or [])))
    h = hashlib.sha256(kb_part.encode("utf-8")).hexdigest()[:32]
    return f"{PREFIX_KB_PRELOAD}{h}"


async def get_kb_preload_cached(knowledge_base_ids: Optional[List[str]]) -> Optional[List[Dict[str, Any]]]:
    """
    Return cached full-KB chunks (content + embedding) if Redis KB preload is enabled and entry exists.
    Used at voice call start so we skip DB load when another call recently loaded the same bot's KB.
    """
    if not getattr(settings, "redis_kb_preload_enabled", False) or not knowledge_base_ids:
        return None
    client = _get_client()
    if not client:
        return None
    key = _make_kb_preload_key(knowledge_base_ids)
    try:
        value = await client.get(key)
        if value is None:
            return None
        data = json.loads(value)
        if isinstance(data, list) and len(data) > 0:
            if logger.isEnabledFor(logging.DEBUG):
                logger.debug("KB preload cache hit for %d KB(s), %d chunks", len(knowledge_base_ids), len(data))
            return data
        return None
    except (json.JSONDecodeError, TypeError) as e:
        logger.debug("Redis get_kb_preload_cached parse failed: %s", e)
        return None
    except Exception as e:
        logger.debug("Redis get_kb_preload_cached failed: %s", e)
        return None


async def set_kb_preload_cached(
    knowledge_base_ids: Optional[List[str]],
    chunks: List[Dict[str, Any]],
) -> None:
    """Store full-KB preload (list of {content, embedding}) in Redis with configured TTL. No-op if disabled or set fails."""
    if not getattr(settings, "redis_kb_preload_enabled", False) or not knowledge_base_ids or not chunks:
        return
    client = _get_client()
    if not client:
        return
    key = _make_kb_preload_key(knowledge_base_ids)
    ttl = getattr(settings, "redis_kb_preload_ttl_seconds", 600)
    try:
        # Embeddings are lists of floats; keep JSON compact
        payload = json.dumps(chunks, separators=(",", ":"))
        await client.set(key, payload, ex=ttl)
        if logger.isEnabledFor(logging.DEBUG):
            logger.debug("KB preload cached for %d KB(s), %d chunks, TTL=%ds", len(knowledge_base_ids), len(chunks), ttl)
    except Exception as e:
        logger.debug("Redis set_kb_preload_cached failed: %s", e)
