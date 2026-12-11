"""Kaleido persistent sync server lifecycle (per Uvicorn worker)."""

from __future__ import annotations

import sys
from types import ModuleType

import pytest

from apps.tenant_app_service import chart_kaleido_runtime as runtime


@pytest.fixture(autouse=True)
def _reset_runtime_state():
    runtime.reset_chart_kaleido_runtime_for_tests()
    yield
    runtime.reset_chart_kaleido_runtime_for_tests()


@pytest.fixture
def fake_kaleido(monkeypatch: pytest.MonkeyPatch) -> dict[str, object]:
    calls: dict[str, object] = {}

    module = ModuleType("kaleido")

    def start_sync_server(*, n: int, silence_warnings: bool = False) -> None:
        calls["start"] = {"n": n, "silence_warnings": silence_warnings}

    def stop_sync_server() -> None:
        calls["stop"] = True

    module.start_sync_server = start_sync_server  # type: ignore[attr-defined]
    module.stop_sync_server = stop_sync_server  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "kaleido", module)
    return calls


def test_start_uses_env_parallelism(fake_kaleido: dict[str, object], monkeypatch: pytest.MonkeyPatch) -> None:
    from apps.config import EnvConfig

    monkeypatch.setattr(EnvConfig, "KALEIDO_SYNC_SERVER_N", 3)

    runtime.start_chart_kaleido_sync_server()

    assert fake_kaleido["start"] == {"n": 3, "silence_warnings": True}
    runtime.start_chart_kaleido_sync_server()
    assert fake_kaleido["start"] == {"n": 3, "silence_warnings": True}


def test_start_skipped_when_disabled(fake_kaleido: dict[str, object], monkeypatch: pytest.MonkeyPatch) -> None:
    from apps.config import EnvConfig

    monkeypatch.setattr(EnvConfig, "KALEIDO_SYNC_SERVER_ENABLED", False)

    runtime.start_chart_kaleido_sync_server()

    assert "start" not in fake_kaleido


def test_stop_only_after_start(fake_kaleido: dict[str, object], monkeypatch: pytest.MonkeyPatch) -> None:
    runtime.stop_chart_kaleido_sync_server()
    assert "stop" not in fake_kaleido

    runtime.start_chart_kaleido_sync_server()
    runtime.stop_chart_kaleido_sync_server()
    assert fake_kaleido["stop"] is True

    runtime.stop_chart_kaleido_sync_server()
    assert fake_kaleido["stop"] is True
