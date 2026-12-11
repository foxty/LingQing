"""HTTP tests for workspace report publish helpers."""

from __future__ import annotations

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from apps.shared.core.auth import get_current_user
from apps.shared.core.exception_handlers import register_exception_handlers
from apps.shared.infra.db.session import get_db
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
        return b"<html></html>", "deck/index.html"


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
    assert resp.headers.get("x-content-type-options") == "nosniff"