"""ObjectStore factory (local default)."""

from __future__ import annotations

from pathlib import Path

import pytest

from apps.shared.infra.storage.factory import get_object_store, reset_object_store_cache
from apps.shared.infra.storage.local_object_store import LocalObjectStore


@pytest.fixture(autouse=True)
def _clear_object_store_cache() -> None:
    reset_object_store_cache()
    yield
    reset_object_store_cache()


def test_get_object_store_local_returns_singleton(tmp_path: Path, monkeypatch) -> None:
    data_root = str(tmp_path / "data")
    monkeypatch.setattr("apps.config.EnvConfig.DATA_ROOT_PATH", data_root)
    monkeypatch.setattr("apps.config.EnvConfig.FILE_STORAGE_TYPE", "local")

    first = get_object_store()
    second = get_object_store()
    assert first is second
    assert isinstance(first, LocalObjectStore)


def test_get_object_store_s3_requires_bucket(monkeypatch) -> None:
    reset_object_store_cache()
    monkeypatch.setattr("apps.config.EnvConfig.DATA_ROOT_PATH", "/data")
    monkeypatch.setattr("apps.config.EnvConfig.FILE_STORAGE_TYPE", "s3")
    monkeypatch.setattr("apps.config.EnvConfig.S3_BUCKET", "")

    with pytest.raises(ValueError, match="S3_BUCKET is required"):
        get_object_store()