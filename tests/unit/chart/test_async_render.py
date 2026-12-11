"""Async offload and concurrency limits for server-side chart rendering."""

from __future__ import annotations

import asyncio
import threading
import time

import pytest

from apps.config import EnvConfig
from apps.shared.chart.async_render import (
    _chart_render_concurrency_limit,
    reset_chart_render_runtime_for_tests,
    run_blocking_chart_render,
)
from apps.shared.chart.types import ChartRenderResult

PNG = b"\x89PNG\r\n\x1a\n"


@pytest.fixture(autouse=True)
def _reset_chart_render_runtime():
    reset_chart_render_runtime_for_tests()
    yield
    reset_chart_render_runtime_for_tests()


def _fake_result(title: str = "Chart") -> ChartRenderResult:
    return ChartRenderResult(svg_bytes=b"<svg/>", png_bytes=PNG, title=title)


@pytest.mark.asyncio
async def test_run_blocking_chart_render_leaves_event_loop_responsive():
    loop_marker = asyncio.Event()

    def slow_render(*, title: str) -> ChartRenderResult:
        time.sleep(0.2)
        return _fake_result(title)

    async def ping_loop():
        await asyncio.sleep(0.05)
        loop_marker.set()

    render_task = asyncio.create_task(run_blocking_chart_render(slow_render, title="Slow"))
    ping_task = asyncio.create_task(ping_loop())
    await asyncio.gather(render_task, ping_task)
    assert loop_marker.is_set()


@pytest.mark.asyncio
async def test_run_blocking_chart_render_runs_sync_fn_in_worker_thread():
    main_thread = threading.current_thread()

    def thread_check(**_kwargs: object) -> ChartRenderResult:
        assert threading.current_thread() is not main_thread
        return _fake_result()

    result = await run_blocking_chart_render(thread_check, title="Thread")
    assert result.title == "Chart"


@pytest.mark.asyncio
async def test_render_semaphore_limits_concurrency():
    reset_chart_render_runtime_for_tests(concurrency=2)
    in_flight = 0
    max_in_flight = 0
    lock = threading.Lock()

    def blocking_render(*, title: str) -> ChartRenderResult:
        nonlocal in_flight, max_in_flight
        with lock:
            in_flight += 1
            max_in_flight = max(max_in_flight, in_flight)
        time.sleep(0.12)
        with lock:
            in_flight -= 1
        return _fake_result(title)

    await asyncio.gather(*[run_blocking_chart_render(blocking_render, title=f"Chart-{i}") for i in range(5)])
    assert max_in_flight <= 2


def test_chart_render_concurrency_matches_kaleido_n(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(EnvConfig, "KALEIDO_SYNC_SERVER_N", 3)
    reset_chart_render_runtime_for_tests()
    assert _chart_render_concurrency_limit() == 3


@pytest.mark.asyncio
async def test_run_blocking_chart_render_propagates_render_errors():
    def boom(**_kwargs: object) -> ChartRenderResult:
        raise ValueError("kaleido failed")

    with pytest.raises(ValueError, match="kaleido failed"):
        await run_blocking_chart_render(boom, title="Bad")
