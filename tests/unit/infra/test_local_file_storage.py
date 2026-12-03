"""Tests for local file storage."""

from io import BytesIO

import pytest

from apps.shared.infra.storage.file_storage import LocalFileStorage


@pytest.mark.asyncio
async def test_save_creates_nested_directories(monkeypatch, tmp_path):
    data_root = str(tmp_path / "data")
    monkeypatch.setattr("apps.config.EnvConfig.DATA_ROOT_PATH", data_root)
    tenant_docs = tmp_path / "data" / "tenants" / "tenant_2" / "documents"

    from apps.config import reset_file_storage_cache
    from apps.shared.infra.storage.factory import reset_object_store_cache

    reset_object_store_cache()
    reset_file_storage_cache()

    storage = LocalFileStorage()
    relative_key = "5/parsed/latest/blocks.json"
    storage_key = await storage.save("2", relative_key, BytesIO(b'{"blocks": []}'))

    saved_path = tenant_docs / relative_key
    assert storage_key == relative_key
    assert saved_path.exists()
    assert saved_path.read_bytes() == b'{"blocks": []}'
