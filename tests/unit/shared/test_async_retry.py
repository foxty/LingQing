"""Unit tests for async_retry."""

from __future__ import annotations

import pytest

from apps.shared.common.async_retry import (
    exception_matches,
    retry_async,
    retry_async_with_attempts,
)


@pytest.mark.asyncio
async def test_retry_async_succeeds_on_second_attempt():
    attempts = 0

    async def op():
        nonlocal attempts
        attempts += 1
        if attempts < 2:
            raise RuntimeError("transient")
        return "ok"

    result = await retry_async(
        op,
        delays_seconds=(0,),
        is_retryable=lambda e: isinstance(e, RuntimeError),
    )
    assert result == "ok"
    assert attempts == 2


@pytest.mark.asyncio
async def test_retry_async_raises_non_retryable_immediately():
    async def op():
        raise ValueError("fatal")

    with pytest.raises(ValueError, match="fatal"):
        await retry_async(op, delays_seconds=(1,), is_retryable=lambda e: isinstance(e, RuntimeError))


class LengthFinishReasonError(Exception):
    pass


def test_exception_matches_type_and_message():
    assert exception_matches(
        LengthFinishReasonError("x"),
        type_names=("lengthfinishreasonerror",),
        message_substrings=(),
    )
    assert exception_matches(
        Exception("length limit was reached"),
        message_substrings=("length limit was reached",),
    )


@pytest.mark.asyncio
async def test_retry_async_with_attempts_succeeds_after_retries():
    calls = 0

    async def operation(attempt: int) -> str:
        nonlocal calls
        calls += 1
        if attempt < 2:
            raise LengthFinishReasonError()
        return "ok"

    shrinks = 0

    def before_retry(_exc: BaseException, _attempt: int) -> None:
        nonlocal shrinks
        shrinks += 1

    value = await retry_async_with_attempts(
        operation,
        max_attempts=4,
        is_retryable=lambda exc, _attempt: isinstance(exc, LengthFinishReasonError),
        before_retry=before_retry,
    )
    assert value == "ok"
    assert calls == 3
    assert shrinks == 2


@pytest.mark.asyncio
async def test_retry_async_with_attempts_exhausted_returns_none():
    async def operation(_attempt: int) -> str:
        raise LengthFinishReasonError()

    value = await retry_async_with_attempts(
        operation,
        max_attempts=2,
        is_retryable=lambda exc, _attempt: isinstance(exc, LengthFinishReasonError),
        raise_on_exhausted=False,
    )
    assert value is None


@pytest.mark.asyncio
async def test_retry_async_with_attempts_non_retryable_raises():
    with pytest.raises(ValueError, match="nope"):
        await retry_async_with_attempts(
            lambda _a: _raise_value_error(),
            max_attempts=3,
            is_retryable=lambda exc, _a: isinstance(exc, LengthFinishReasonError),
        )


async def _raise_value_error() -> str:
    raise ValueError("nope")