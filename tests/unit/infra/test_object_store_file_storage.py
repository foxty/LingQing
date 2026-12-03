"""Unit tests for ObjectStoreFileStorage."""

from __future__ import annotations

from io import BytesIO
from pathlib import Path

import pytest

from apps.config import get_tenant_documents_path
from apps.shared.infra.storage.object_store_file_storage import ObjectStoreFileStorage
from apps.shared.infra.storage.paths import resolve_storage_ref


@pytest.mark.asyncio
async def test_object_store_file_storage_matches_tenant_layout(tmp_path: Path, monkeypatch) -> None:
    data_root = str(tmp_path / "data")
    monkeypatch.setattr("apps.config.EnvConfig.DATA_ROOT_PATH", data_root)

    storage = ObjectStoreFileStorage()
    relative = await storage.save("5", "11/original/note.pdf", BytesIO(b"hello"))
    assert relative == "11/original/note.pdf"

    resolved = resolve_storage_ref(5, relative)
    assert await storage.read(resolved) == b"hello"
    assert await storage.exists(resolved)
    assert await storage.get_size(resolved) == 5
    local_path = await storage.get_local_path(resolved)
    assert local_path.endswith("note.pdf")

    key = storage.resolve_key_for_diagnostics(resolved)
    assert key == "tenants/t5/documents/11/original/note.pdf"

    assert await storage.delete(resolved)
    assert not await storage.exists(resolved)

    on_disk = Path(get_tenant_documents_path(5)) / "11" / "original" / "note.pdf"
    assert not on_disk.exists()


@pytest.mark.asyncio
async def test_get_file_storage_local_returns_object_store_adapter(monkeypatch, tmp_path: Path) -> None:
    from apps.config import get_file_storage, reset_file_storage_cache

    monkeypatch.setattr("apps.config.EnvConfig.FILE_STORAGE_TYPE", "local")
    monkeypatch.setattr("apps.config.EnvConfig.DATA_ROOT_PATH", str(tmp_path / "data"))
    reset_file_storage_cache()

    storage = get_file_storage()
    from apps.shared.infra.storage.file_storage import LocalFileStorage

    assert storage is not None and isinstance(storage, LocalFileStorage)


@pytest.mark.asyncio
async def test_get_file_storage_s3_uses_object_store_bridge(monkeypatch) -> None:
    from unittest.mock import MagicMock

    from apps.config import get_file_storage, reset_file_storage_cache

    monkeypatch.setattr("apps.config.EnvConfig.FILE_STORAGE_TYPE", "s3")
    monkeypatch.setattr("apps.config.EnvConfig.S3_BUCKET", "unit-bucket")
    monkeypatch.setattr(
        "apps.shared.infra.storage.s3_object_store.create_s3_client",
        lambda **_kwargs: MagicMock(),
    )
    reset_file_storage_cache()
    from apps.shared.infra.storage.factory import reset_object_store_cache

    reset_object_store_cache()

    storage = get_file_storage()
    from apps.shared.infra.storage.object_store_file_storage import ObjectStoreFileStorage

    assert isinstance(storage, ObjectStoreFileStorage)