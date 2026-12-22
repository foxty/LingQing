"""HTTP tests for report routes."""

from __future__ import annotations

from datetime import datetime, timezone

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from apps.shared.core.auth import get_current_user
from apps.shared.core.exception_handlers import register_exception_handlers
from apps.shared.infra.db.session import get_db
from apps.shared.report.domain import REPORT_METADATA_STORAGE, REPORT_STORAGE_WORKSPACE
from apps.shared.report.schemas import ReportDTO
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


def _report_dto(report_id: int = 23) -> ReportDTO:
    now = datetime(2026, 1, 1, tzinfo=timezone.utc)
    return ReportDTO(
        id=report_id,
        tenant_id=1,
        owner_id=7,
        source_thread_id="thread_ws",
        title="Deck",
        content="",
        format="html",
        status="active",
        report_metadata={
            REPORT_METADATA_STORAGE: REPORT_STORAGE_WORKSPACE,
            "entry_path": "deck/index.html",
        },
        created_at=now,
        updated_at=now,
        owner_username="member",
    )


class _FakeReportService:
    async def workspace_publish_status_for_actor(self, *, actor, entry_path: str):
        return {
            "entry_path": "deck/index.html",
            "published": True,
            "report_id": 23,
            "report_url": "/reports/23",
            "title": "Deck",
        }

    async def list_reports_for_actor(self, *, actor, limit: int = 50, offset: int = 0):
        return [_report_dto(23)]

    async def get_report_for_actor(self, report_id: int, *, actor):
        return _report_dto(report_id)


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


def test_list_reports_returns_report_response_shape(app, client, monkeypatch):
    monkeypatch.setattr(
        reports.ReportService,
        "create",
        classmethod(lambda cls, *, tenant_id, db_session: _FakeReportService()),
    )
    resp = client.get("/reports")
    assert resp.status_code == 200
    body = resp.json()
    assert len(body) == 1
    row = body[0]
    assert row["id"] == 23
    assert row["storage"] == "workspace"
    assert row["report_url"] == "/reports/23"
    assert row["metadata"]["entry_path"] == "deck/index.html"


def test_get_report_returns_report_response_shape(app, client, monkeypatch):
    monkeypatch.setattr(
        reports.ReportService,
        "create",
        classmethod(lambda cls, *, tenant_id, db_session: _FakeReportService()),
    )
    resp = client.get("/reports/23")
    assert resp.status_code == 200
    body = resp.json()
    assert body["id"] == 23
    assert body["storage"] == "workspace"
    assert body["report_url"] == "/reports/23"
    assert body["metadata"]["storage"] == "workspace"