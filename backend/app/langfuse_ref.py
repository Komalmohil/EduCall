"""Hold a reference to the Langfuse client so we can flush without using get_client (not in all SDK versions)."""

import asyncio
from typing import Any, Awaitable, Dict, Optional, TypeVar

T = TypeVar("T")

_langfuse_client = None


def _flush_sync(client) -> None:
    """Run client.flush() in a thread so it doesn't block the event loop."""
    try:
        client.flush()
    except Exception:
        pass


def set_langfuse_client(client):  # noqa: D401
    """Set the global Langfuse client (called from main lifespan)."""
    global _langfuse_client
    _langfuse_client = client


def get_langfuse_client():
    """Return the Langfuse client for flush/tracing. Prefer SDK get_client() so we flush the same client @observe uses."""
    try:
        from langfuse import get_client
        return get_client()
    except Exception:
        pass
    return _langfuse_client


async def run_with_trace(
    name: str,
    metadata: Optional[Dict[str, Any]] = None,
    coro: Optional[Awaitable[T]] = None,
) -> T:
    """
    Run an async coroutine under a Langfuse trace/span so all nested observations (e.g. LLM generations) appear as children.
    Use for agent turns (chat, voice, pass-control) so traces show up in Langfuse with a clear name and metadata.
    """
    if coro is None:
        raise ValueError("run_with_trace requires a coroutine to run")
    client = get_langfuse_client()
    if client is None:
        return await coro
    obs = getattr(client, "start_as_current_observation", None) or getattr(client, "trace", None)
    if not obs:
        return await coro
    try:
        ctx = obs(as_type="span", name=name, input=metadata or {})
        # Some SDK versions return StatefulTraceClient instead of a context manager
        if not hasattr(ctx, "__enter__") or not hasattr(ctx, "__exit__"):
            return await coro
        span = ctx.__enter__()
    except Exception:
        return await coro
    try:
        result = await coro
        if hasattr(span, "update"):
            try:
                span.update(output={"status": "ok"})
            except Exception:
                pass
        return result
    finally:
        try:
            ctx.__exit__(None, None, None)
        except Exception:
            pass
        # Flush in background so Langfuse API errors/slowness don't add latency to the response
        try:
            asyncio.create_task(asyncio.to_thread(_flush_sync, client))
        except Exception:
            try:
                client.flush()
            except Exception:
                pass
