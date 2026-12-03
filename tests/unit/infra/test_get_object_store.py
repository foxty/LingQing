"""ObjectStore factory (local default)."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock

import pytest

from apps.config import EnvConfig
from apps.shared.infra.storage.factory import get_object_store, reset_object_store_cache
from apps.shared.infra.storage.local_object_store import LocalObjectStore
from apps.shared.infra.storage.s3_object_store import S3ObjectStore


@pytest.fixture(autouse=True)
def _clear_object_store_cache() -> None:
    reset_object_store_cache()
    yield
    reset_object_store_cache()


def test_get_object_store_local_returns_singleton(tmp_path: Path, monkeypatch) -> None:
    data_root = str(tmp_path / "data")
    monkeypatch.setattr(EnvConfig, "DATA_ROOT_PATH", data_root)
    monkeypatch.setattr(EnvConfig, "FILE_STORAGE_TYPE", "local")

    first = get_object_store()
    second = get_object_store()
    assert first is second
    assert isinstance(first, LocalObjectStore)


def test_get_object_store_s3_returns_singleton(monkeypatch) -> None:
    reset_object_store_cache()
    monkeypatch.setattr(EnvConfig, "S3_BUCKET", "unit-test-bucket")
    monkeypatch.setattr(EnvConfig, "FILE_STORAGE_TYPE", "s3")
    monkeypatch.setattr(
        "apps.shared.infra.storage.s3_object_store.create_s3_client",
        lambda **_kwargs: MagicMock(),
    )

    first = get_object_store()
    second = get_object_store()
    assert first is second
    assert isinstance(first, S3ObjectStore)
