"""Unit tests for LocalObjectStore."""

from __future__ import annotations

from pathlib import Path

import pytest

from apps.config import get_tenant_media_path
from apps.shared.chart.object_keys import chart_artifact_object_key
from apps.shared.document.object_keys import document_object_key
from apps.shared.user_workspace.object_keys import workspace_object_key
from apps.shared.common.data_paths import get_tenant_documents_dir, get_tenant_media_dir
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
    key = workspace_object_key(tenant_id=2, user_id=9, relative_key="decks/index.html")
    path = store.resolve_key_to_path(key)
    assert path.as_posix().endswith("/tenants/tenant_2/workspace/user_9/decks/index.html")


@pytest.mark.asyncio
async def test_list_prefixes_resolve_with_resolve_key_to_path(tmp_path: Path) -> None:
    data_root = str(tmp_path / "data")
    store = LocalObjectStore(data_root=data_root)
    await store.put_bytes(
        workspace_object_key(tenant_id=1, user_id=5, relative_key="decks/index.html"), b"x"
    )
    await store.put_bytes(document_object_key(tenant_id=1, relative_key="a/b.txt"), b"y")

    listed = await store.list_keys("tenants/t1", max_keys=20, delimiter="/")
    for raw_prefix in listed.prefixes:
        logical = raw_prefix.rstrip("/")
        store.resolve_key_to_path(logical)

    workspace_list = await store.list_keys("tenants/t1/workspace", max_keys=20, delimiter="/")
    for raw_prefix in workspace_list.prefixes:
        store.resolve_key_to_path(raw_prefix.rstrip("/"))


@pytest.mark.asyncio
async def test_list_keys_directory_prefixes(tmp_path: Path) -> None:
    data_root = str(tmp_path / "data")
    store = LocalObjectStore(data_root=data_root)
    workspace_key = workspace_object_key(tenant_id=1, user_id=5, relative_key="decks/index.html")
    doc_key = document_object_key(tenant_id=1, relative_key="a/b.txt")

    await store.put_bytes(workspace_key, b"<html>")
    await store.put_bytes(doc_key, b"doc")

    listed_user = await store.list_keys("tenants/t1/workspace/u5", max_keys=100)
    assert workspace_key in listed_user.keys

    listed_tenant = await store.list_keys("tenants/t1", max_keys=100)
    assert workspace_key in listed_tenant.keys
    assert doc_key in listed_tenant.keys

    listed_workspace = await store.list_keys("tenants/t1/workspace", max_keys=100)
    assert workspace_key in listed_workspace.keys

    delim = await store.list_keys("tenants/t1", max_keys=100, delimiter="/")
    assert any(p.startswith("tenants/t1/documents") for p in delim.prefixes)
    assert any(p.startswith("tenants/t1/workspace") for p in delim.prefixes)


@pytest.mark.asyncio
async def test_data_root_split_brain_documents(monkeypatch, tmp_path: Path) -> None:
    env_root = str(tmp_path / "env_x")
    own_root = str(tmp_path / "own_y")
    monkeypatch.setattr("apps.config.EnvConfig.DATA_ROOT_PATH", env_root)

    store = LocalObjectStore(data_root=own_root)
    key = "tenants/t1/documents/a/b.txt"
    await store.put_bytes(key, b"payload")

    listed = await store.list_keys("tenants/t1/documents", max_keys=10)
    assert key in listed.keys

    payload = await store.get_bytes(key)
    assert payload == b"payload"

    env_doc = Path(get_tenant_documents_dir(env_root, 1)) / "a" / "b.txt"
    own_doc = Path(get_tenant_documents_dir(own_root, 1)) / "a" / "b.txt"
    assert not env_doc.is_file()
    assert own_doc.is_file()


@pytest.mark.asyncio
async def test_head_missing_key_does_not_mkdir(tmp_path: Path) -> None:
    data_root = str(tmp_path / "data")
    store = LocalObjectStore(data_root=data_root)
    docs_dir = Path(get_tenant_documents_dir(data_root, 4242))
    assert not docs_dir.exists()

    meta = await store.head("tenants/t4242/documents/none/f.pdf")
    assert meta.exists is False
    assert not docs_dir.exists()