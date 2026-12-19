"""Binary workspace writes."""

from __future__ import annotations

from pathlib import Path

import pytest

from apps.shared.common.exceptions import ValidationError
from apps.shared.user_workspace.blob_store import UserWorkspaceBlobStore
from apps.shared.user_workspace.service import UserWorkspaceService


def test_write_binary_file_under_threads(tmp_path: Path) -> None:
    service = UserWorkspaceService(tenant_id=1, user_id=10, data_root=str(tmp_path))
    payload = b"\x50\x4b\x03\x04"
    result = service.write_binary_file("threads/t1/review.xlsx", payload)
    assert result["path"] == "threads/t1/review.xlsx"
    assert result["sandbox_path"] == "/workspace/threads/t1/review.xlsx"
    store = UserWorkspaceBlobStore.for_user(tenant_id=1, user_id=10, data_root=str(tmp_path))
    assert store.read_bytes("threads/t1/review.xlsx") == payload


def test_write_binary_file_under_scripts(tmp_path: Path) -> None:
    service = UserWorkspaceService(tenant_id=1, user_id=10, data_root=str(tmp_path))
    payload = b"\x50\x4b\x03\x04"
    result = service.write_binary_file("scripts/export.xlsx", payload)
    assert result["path"] == "scripts/export.xlsx"


def test_write_binary_file_rejects_bad_suffix(tmp_path: Path) -> None:
    service = UserWorkspaceService(tenant_id=1, user_id=10, data_root=str(tmp_path))
    with pytest.raises(ValidationError):
        service.write_binary_file("scripts/evil.bin", b"data")