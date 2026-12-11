"""HTTP tests for workspace report publish helpers."""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from jose import JWTError
from jose import jwt as jose_jwt

from apps.shared.core.auth import get_current_user
from apps.shared.core.exception_handlers import register_exception_handlers
from apps.shared.infra.db.session import get_db
from apps.shared.report.workspace_asset_cookie import report_workspace_asset_cookie_name
from apps.shared.schemas.user import UserDTO
from apps.tenant_app_service.routers import reports


@pytest.fixture
def app():
    api = FastAPI()
    register_exception_handlers(api)
    api.include_router(reports.router)

    async def _fake_user():
        return UserDTO(id=7, username="member", role="member", tenant_id=1, tenant_name="t1")

    async def _fake_db():
        yield object()

    api.dependency_overrides[get_current_user] = _fake_user
    api.dependency_overrides[get_db] = _fake_db
    return api


@pytest.fixture
def client(app):
    return TestClient(app)


class _FakeReportService:
    async def workspace_publish_status_for_actor(self, *, actor, entry_path: str):
        return {
            "entry_path": "deck/index.html",
            "published": True,
            "report_id": 23,
            "report_url": "/reports/23",
            "title": "Deck",
        }


def test_workspace_publish_status_ok(app, client, monkeypatch):
    monkeypatch.setattr(
        reports.ReportService,
        "create",
        classmethod(lambda cls, *, tenant_id, db_session: _FakeReportService()),
    )
    resp = client.get("/reports/workspace-publish-status", params={"entry_path": "deck/index.html"})
    assert resp.status_code == 200
    body = resp.json()
    assert body["published"] is True
    assert body["report_id"] == 23


class _FakeReportServiceAssets:
    async def read_workspace_asset_for_actor(self, *, report_id: int, asset_path: str, actor):
        is_entry = asset_path == "index.html"
        grants = ([], []) if is_entry else None
        if asset_path.endswith(".css"):
            return b"body{}", "deck/styles.css", False, None
        return b"<html></html>", "deck/index.html", is_entry, grants


def test_report_workspace_asset_sets_csp_sandbox_headers(app, client, monkeypatch):
    monkeypatch.setattr(
        reports.ReportService,
        "create",
        classmethod(lambda cls, *, tenant_id, db_session: _FakeReportServiceAssets()),
    )
    resp = client.get("/reports/23/workspace/index.html")
    assert resp.status_code == 200
    csp = resp.headers.get("content-security-policy", "")
    assert csp.startswith("sandbox ")
    assert "allow-scripts" in csp
    assert "allow-forms" in csp
    # The whole point of DAI-49: `allow-same-origin` would let report scripts
    # drop the sandbox and read the portal's localStorage JWT. Guard it here so
    # a future edit to the header constant cannot silently reintroduce it.
    assert "allow-same-origin" not in csp
    assert "allow-top-navigation" not in csp
    assert resp.headers.get("x-content-type-options") == "nosniff"


class _FakeMembershipResult:
    def scalar_one_or_none(self):
        return SimpleNamespace(status="active")


class _FakeAuthDb:
    async def execute(self, _stmt):
        return _FakeMembershipResult()


def _auth_db_user():
    return SimpleNamespace(
        tenant_id=9,
        username="u1",
        role="member",
        preferences={},
        status="active",
    )


def _auth_tenant():
    return SimpleNamespace(id=9, name="t9")


def _session_jwt_payload():
    return {
        "user_id": 7,
        "sub": "u1",
        "role": "member",
        "tenant_id": 9,
        "tenant_name": "t9",
    }


@pytest.fixture
def app_with_real_auth():
    api = FastAPI()
    register_exception_handlers(api)
    api.include_router(reports.router)

    async def _fake_db():
        yield _FakeAuthDb()

    api.dependency_overrides[get_db] = _fake_db
    return api


def test_report_workspace_subresource_uses_asset_cookie_without_session(monkeypatch, app_with_real_auth):
    """CSP sandbox drops session cookies on relative assets; entry must mint a scoped cookie."""

    async def _fake_get_by_id(self, record_id: int):
        if record_id == 7:
            return _auth_db_user()
        if record_id == 9:
            return _auth_tenant()
        return None

    monkeypatch.setattr(
        reports.ReportService,
        "create",
        classmethod(lambda cls, *, tenant_id, db_session: _FakeReportServiceAssets()),
    )
    real_jwt_decode = jose_jwt.decode

    def _jwt_decode_passthrough(token, key, algorithms=None, **kwargs):
        try:
            return real_jwt_decode(token, key, algorithms=algorithms, **kwargs)
        except JWTError:
            return _session_jwt_payload()

    monkeypatch.setattr("apps.shared.core.auth.jwt.decode", _jwt_decode_passthrough)
    monkeypatch.setattr("apps.shared.core.auth.BaseRepository.get_by_id", _fake_get_by_id)

    client = TestClient(app_with_real_auth)
    client.cookies.set("access_token", "session-jwt-token")
    entry = client.get("/reports/23/workspace/index.html")
    assert entry.status_code == 200
    cookie_names = {cookie.name for cookie in client.cookies.jar}
    assert report_workspace_asset_cookie_name(23) in cookie_names

    del client.cookies["access_token"]
    asset = client.get("/reports/23/workspace/styles.css")
    assert asset.status_code == 200
