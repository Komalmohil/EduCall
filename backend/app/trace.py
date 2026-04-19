"""Minimal tracing helpers.

This project previously supported Langfuse tracing. To keep the code paths stable
without pulling Langfuse as a dependency, we provide no-op wrappers here.
"""

from __future__ import annotations

from typing import Any, Awaitable, Dict, Optional, TypeVar

T = TypeVar("T")


async def run_with_trace(
    name: str,
    metadata: Optional[Dict[str, Any]] = None,
    coro: Optional[Awaitable[T]] = None,
) -> T:
    if coro is None:
        raise ValueError("run_with_trace requires a coroutine to run")
    return await coro

