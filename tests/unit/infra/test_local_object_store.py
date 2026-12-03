"""Unit tests for LocalObjectStore."""

from __future__ import annotations

from pathlib import Path

import pytest

from apps.config import get_tenant_media_path
from apps.shared.chart.object_keys import chart_artifact_object_key
from apps.shared.infra.storage.local_object_store import LocalObjectStore, ObjectNotFoundError


@pytest.mark.asyncio
async def test_local_object_store_roundtrip_chart_bytes(tmp_path: Path, monkeypatch) -> None:
    data_root = str(tmp_path / "data")
    monkeypatch.setattr("apps.config.EnvConfig.DATA_ROOT_PATH", data_root)

    store = LocalObjectStore(data_root=data_root)
    key = chart_artifact_object_key(tenant_id=3, chart_id=11, filename="chart.png")

    await store.put_bytes(key, b"\x89PNG")
    payload = await store.get_bytes(key)
    assert payload == b"\x89PNG"

    on_disk = Path(get_tenant_media_path(3)) / "charts" / "11" / "chart.png"
    assert on_disk.is_file()


@pytest.mark.asyncio
async def test_local_object_store_missing_raises(tmp_path: Path) -> None:
    store = LocalObjectStore(data_root=str(tmp_path / "data"))
    key = chart_artifact_object_key(tenant_id=1, chart_id=1, filename="chart.svg")
    with pytest.raises(ObjectNotFoundError):
        await store.get_bytes(key)


def test_resolve_key_to_path_maps_media_chart_to_tenant_layout(tmp_path: Path, monkeypatch) -> None:
    data_root = str(tmp_path / "data")
    monkeypatch.setattr("apps.config.EnvConfig.DATA_ROOT_PATH", data_root)

    store = LocalObjectStore(data_root=data_root)
    key = chart_artifact_object_key(tenant_id=7, chart_id=3, filename="chart.svg")
    resolved = store.resolve_key_to_path(key)

    expected = Path(get_tenant_media_path(7)) / "charts" / "3" / "chart.svg"
    assert resolved == expected


@pytest.mark.parametrize(
    "key",
    [
        "not-a-key",
        "tenants/t1/unknown/.file",
        "tenants/x9/media/charts/1/chart.svg",
        "tenants/t1/workspace/charts/1/chart.svg",
    ],
)
def test_resolve_key_to_path_rejects_invalid_keys(tmp_path: Path, key: str) -> None:
    store = LocalObjectStore(data_root=str(tmp_path / "data"))
    with pytest.raises(ValueError):
        store.resolve_key_to_path(key)


def test_resolve_key_to_path_rejects_media_sibling_escape(tmp_path: Path, monkeypatch) -> None:
    data_root = str(tmp_path / "data")
    monkeypatch.setattr("apps.config.EnvConfig.DATA_ROOT_PATH", data_root)

    media = Path(get_tenant_media_path(1))
    media_x = media.parent / "media_x"
    media.mkdir(parents=True, exist_ok=True)
    media_x.mkdir(parents=True, exist_ok=True)
    (media_x / "chart.png").write_bytes(b"VICTIM CHART")

    store = LocalObjectStore(data_root=data_root)
    with pytest.raises(ValueError, match="outside media"):
        store.resolve_key_to_path("tenants/t1/media/../media_x/chart.png")


def test_resolve_key_to_path_workspace_scope(tmp_path: Path) -> None:
    data_root = str(tmp_path / "data")
    store = LocalObjectStore(data_root=data_root)
    key = "tenants/t2/workspace/u9/decks/index.html"
    path = store.resolve_key_to_path(key)
    assert path.as_posix().endswith("/tenants/tenant_2/workspace/user_9/decks/index.html")