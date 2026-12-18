"""Shared async retry helpers (fixed backoff, predicate-based)."""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable, Sequence
from typing import TypeVar

from apps.shared.infra.logging import get_logger

logger = get_logger(__name__)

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


def exception_matches(
    exc: BaseException,
    *,
    type_names: tuple[str, ...] = (),
    message_substrings: tuple[str, ...] = (),
) -> bool:
    """Return True when the exception type name or message matches any marker (case-insensitive)."""
    lowered_name = type(exc).__name__.lower()
    if any(marker in lowered_name for marker in type_names):
        return True
    lowered_message = str(exc).lower()
    return any(marker in lowered_message for marker in message_substrings)


def _delay_before_retry(attempt: int, delays: Sequence[float] | Callable[[int], float] | None) -> float:
    if delays is None:
        return 0.0
    if callable(delays):
        return max(0.0, delays(attempt))
    if not delays:
        return 0.0
    if attempt < len(delays):
        return max(0.0, delays[attempt])
    return max(0.0, delays[-1])


async def retry_async_with_attempts(
    operation: Callable[[int], Awaitable[T]],
    *,
    max_attempts: int,
    is_retryable: Callable[[BaseException, int], bool],
    before_retry: Callable[[BaseException, int], Awaitable[None] | None] | None = None,
    delay_before_retry: Sequence[float] | Callable[[int], float] | None = None,
    raise_on_exhausted: bool = True,
    exhausted_log: str | None = None,
) -> T | None:
    """Run ``operation(attempt)`` until success or attempts are exhausted.

    ``is_retryable(exc, attempt)`` decides whether to retry. ``before_retry`` runs after a
    retryable failure and before optional sleep. When ``raise_on_exhausted`` is False, returns
    ``None`` instead of re-raising the last retryable error.
    """
    last_exc: BaseException | None = None
    for attempt in range(max_attempts):
        try:
            return await operation(attempt)
        except Exception as exc:
            if not is_retryable(exc, attempt):
                raise
            last_exc = exc
            if attempt >= max_attempts - 1:
                if exhausted_log:
                    logger.warning("%s", exhausted_log)
                if raise_on_exhausted:
                    raise
                return None
            if before_retry is not None:
                hook = before_retry(exc, attempt)
                if asyncio.iscoroutine(hook):
                    await hook
            delay = _delay_before_retry(attempt, delay_before_retry)
            if delay:
                await asyncio.sleep(delay)
    if raise_on_exhausted:
        assert last_exc is not None
        raise last_exc
    return None
