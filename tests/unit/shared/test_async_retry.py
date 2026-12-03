"""Unit tests for async_retry."""

from __future__ import annotations

import pytest

from apps.shared.common.async_retry import retry_async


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