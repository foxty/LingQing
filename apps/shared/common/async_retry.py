"""Shared async retry helpers (fixed backoff, predicate-based)."""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable, Sequence
from typing import TypeVar

T = TypeVar("T")

# Suitable for “peer not ready yet” startup races (scheduler vs migrations, etc.)
STARTUP_BACKOFF_SECONDS: tuple[int, ...] = (2, 4, 8, 16, 30)


async def retry_async(
    operation: Callable[[], Awaitable[T]],
    *,
    delays_seconds: Sequence[int] = STARTUP_BACKOFF_SECONDS,
    is_retryable: Callable[[BaseException], bool],
    before_retry_sleep: Callable[[BaseException, int], None] | None = None,
) -> T:
    """Run ``operation``; on retryable failures, sleep using ``delays_seconds`` between attempts.

    The first attempt runs immediately. Each retryable failure is followed by the next delay
    in the sequence; after the final delay is exhausted, the last retryable error is re-raised.
    """
    last_exc: BaseException | None = None
    for index, delay in enumerate((0, *delays_seconds)):
        if delay:
            await asyncio.sleep(delay)
        try:
            return await operation()
        except Exception as exc:
            if not is_retryable(exc):
                raise
            last_exc = exc
            if before_retry_sleep is not None and index < len(delays_seconds):
                before_retry_sleep(exc, index)
    assert last_exc is not None
    raise last_exc
