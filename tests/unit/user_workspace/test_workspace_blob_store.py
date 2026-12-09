"""Tests for user workspace ObjectStore adapter."""

from __future__ import annotations

from pathlib import Path

import pytest

from apps.shared.infra.storage.local_object_store import LocalObjectStore, ObjectNotFoundError
from apps.shared.user_workspace.blob_store import UserWorkspaceBlobStore
from apps.shared.user_workspace.object_keys import workspace_object_key


def test_workspace_blob_store_roundtrip_via_object_key(tmp_path: Path) -> None:
    data_root = str(tmp_path / "data")
    store = UserWorkspaceBlobStore.for_user(tenant_id=2, user_id=9, data_root=data_root)
    key = workspace_object_key(tenant_id=2, user_id=9, relative_key="deck/index.html")
    assert store.object_key("deck/index.html") == key

    store.write_bytes("deck/index.html", b"<html>ok</html>", content_type="text/html")
    assert store.read_bytes("deck/index.html") == b"<html>ok</html>"

    local = LocalObjectStore(data_root=data_root)
    path = local.resolve_key_to_path(key)
    assert path.is_file()
    assert path.read_bytes() == b"<html>ok</html>"


def test_workspace_blob_store_read_missing_raises(tmp_path: Path) -> None:
    store = UserWorkspaceBlobStore.for_user(tenant_id=1, user_id=1, data_root=str(tmp_path / "data"))
    with pytest.raises(ObjectNotFoundError):
        store.read_bytes("missing.txt")
