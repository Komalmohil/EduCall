"""Caching (Redis-backed RAG, response, and audio cache)."""

from app.cache.redis_cache import (
    get_rag_cached,
    set_rag_cached,
    get_response_cached,
    set_response_cached,
    get_audio_cached,
    set_audio_cached,
    get_kb_preload_cached,
    set_kb_preload_cached,
    is_redis_available,
)

__all__ = [
    "get_rag_cached",
    "set_rag_cached",
    "get_response_cached",
    "set_response_cached",
    "get_audio_cached",
    "set_audio_cached",
    "get_kb_preload_cached",
    "set_kb_preload_cached",
    "is_redis_available",
]
