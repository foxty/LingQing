"""HTTP tests for per-user workspace preview routes."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from apps.shared.core.auth import get_current_user
from apps.shared.infra.user_workspace.fs import write_workspace_file
from apps.shared.schemas.user import UserDTO
from apps.shared.user_workspace.domain import (
    ALLOWED_WORKSPACE_WRITE_SUFFIXES,
    DEFAULT_WRITE_MAX_BYTES,
)
from apps.tenant_app_service.routers import user_workspace


@pytest.fixture
def app(monkeypatch, tmp_path: Path):
    data_root = str(tmp_path / "data")
    monkeypatch.setattr("apps.config.EnvConfig.DATA_ROOT_PATH", data_root)

    api = FastAPI()
    api.include_router(user_workspace.router)

    victim_root = (
        Path(data_root) / "tenants" / "tenant_1" / "workspace" / "user_50"
    )
    victim_root.mkdir(parents=True)
    (victim_root / "secret.html").write_text(
        "<h1>TOP SECRET user 50 workspace</h1>",
        encoding="utf-8",
    )

    async def _user_five():
        return UserDTO(id=5, username="u5", role="member", tenant_id=1, tenant_name="t1")

    api.dependency_overrides[get_current_user] = _user_five
    return api


@pytest.fixture
def client(app):
    return TestClient(app)


_AGENT_IO = {
    "max_bytes": DEFAULT_WRITE_MAX_BYTES,
    "allowed_suffixes": ALLOWED_WORKSPACE_WRITE_SUFFIXES,
}


def test_preview_rejects_traversal_to_sibling_user_workspace(app, client, tmp_path: Path) -> None:
    """User A must not read user B files via ../user_50/... preview paths."""
    data_root = str(tmp_path / "data")
    # Ensure attacker tree exists so a bug would return 200 with victim content.
    write_workspace_file(data_root, 1, 5, "own.html", "<p>mine</p>", **_AGENT_IO)

    for asset_path in (
        "../user_50/secret.html",
        "..%2fuser_50%2fsecret.html",
        "%2e%2e%2fuser_50%2fsecret.html",
    ):
        response = client.get(f"/user-workspace/preview/{asset_path}")
        assert response.status_code == 404, asset_path
        assert "TOP SECRET" not in response.text


def test_download_serves_attachment(client, app, tmp_path: Path) -> None:
    data_root = str(tmp_path / "data")
    owner_root = Path(data_root) / "tenants" / "tenant_1" / "workspace" / "user_5" / "exports"
    owner_root.mkdir(parents=True, exist_ok=True)
    (owner_root / "summary.xlsx").write_bytes(b"PK\x03\x04fake-xlsx")

    response = client.get("/user-workspace/download/exports/summary.xlsx")
    assert response.status_code == 200
    assert response.content == b"PK\x03\x04fake-xlsx"
    assert 'attachment; filename="summary.xlsx"' in response.headers.get("content-disposition", "")


def test_download_allows_suffix_outside_write_allowlist(client, app, tmp_path: Path) -> None:
    """Owner download is auth + path + size only (no suffix gate)."""
    data_root = str(tmp_path / "data")
    owner_root = Path(data_root) / "tenants" / "tenant_1" / "workspace" / "user_5" / "misc"
    owner_root.mkdir(parents=True, exist_ok=True)
    (owner_root / "legacy.bin").write_bytes(b"\x00\x01\x02")

    response = client.get("/user-workspace/download/misc/legacy.bin")
    assert response.status_code == 200
    assert response.content == b"\x00\x01\x02"


def test_download_allows_files_larger_than_preview_serve_cap(client, app, tmp_path: Path) -> None:
    """Owner download cap matches binary write (15 MiB), not 5 MiB preview/serve."""
    from apps.shared.user_workspace.domain import DEFAULT_SERVE_MAX_BYTES

    data_root = str(tmp_path / "data")
    owner_root = Path(data_root) / "tenants" / "tenant_1" / "workspace" / "user_5" / "exports"
    owner_root.mkdir(parents=True, exist_ok=True)
    payload = b"x" * (DEFAULT_SERVE_MAX_BYTES + 1)
    (owner_root / "large.xlsx").write_bytes(payload)

    response = client.get("/user-workspace/download/exports/large.xlsx")
    assert response.status_code == 200
    assert response.content == payload