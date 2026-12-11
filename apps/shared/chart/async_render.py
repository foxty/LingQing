"""Run synchronous Plotly/Kaleido chart export off the asyncio event loop."""

from __future__ import annotations

import asyncio
import time
from collections.abc import Callable
from typing import Any

from apps.shared.chart.types import ChartRenderResult
from apps.shared.infra.logging import get_logger

logger = get_logger(__name__)

# Kaleido is CPU/subprocess-heavy; cap concurrent exports per API worker process.
_DEFAULT_CHART_RENDER_CONCURRENCY = 2
_QUEUE_WARN_SECONDS = 0.1

_render_semaphore: asyncio.Semaphore | None = None
_render_concurrency_limit = _DEFAULT_CHART_RENDER_CONCURRENCY


def _get_render_semaphore() -> asyncio.Semaphore:
    global _render_semaphore
    if _render_semaphore is None:
        _render_semaphore = asyncio.Semaphore(_render_concurrency_limit)
    return _render_semaphore


def reset_chart_render_runtime_for_tests(*, concurrency: int | None = None) -> None:
    """Reset module-level semaphore state (unit tests only)."""
    global _render_semaphore, _render_concurrency_limit
    if concurrency is None:
        _render_concurrency_limit = _DEFAULT_CHART_RENDER_CONCURRENCY
        _render_semaphore = None
        return
    if concurrency < 1:
        raise ValueError("concurrency must be >= 1")
    _render_concurrency_limit = concurrency
    _render_semaphore = asyncio.Semaphore(concurrency)


async def run_blocking_chart_render(
    render_fn: Callable[..., ChartRenderResult],
    /,
    **kwargs: Any,
) -> ChartRenderResult:
    """Invoke a synchronous chart renderer in a worker thread with bounded concurrency."""
    sem = _get_render_semaphore()
    wait_started = time.monotonic()
    async with sem:
        wait_s = time.monotonic() - wait_started
        if wait_s >= _QUEUE_WARN_SECONDS:
            logger.warning(
                "Chart render queued %.2fs waiting for Kaleido slot (title=%r)",
                wait_s,
                kwargs.get("title"),
            )
        return await asyncio.to_thread(render_fn, **kwargs)
