"""Unit tests for report workspace capability cookies."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient
from jose import jwt

from apps.config import get_settings
from apps.shared.core.auth import get_current_user
from apps.shared.infra.db.session import get_db
from apps.shared.report.workspace_asset_cookie import (
    REPORT_WORKSPACE_ASSET_TOKEN_TYPE,
    decode_report_workspace_asset_token,
    issue_report_workspace_asset_token,
    report_workspace_asset_cookie_name,
    report_workspace_embed_cookie_name,
)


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


@pytest.fixture
def auth_app(monkeypatch):
    async def _fake_get_by_id(self, record_id: int):
        if record_id == 7:
            return _auth_db_user()
        if record_id == 9:
            return _auth_tenant()
        return None

    monkeypatch.setattr("apps.shared.core.auth.BaseRepository.get_by_id", _fake_get_by_id)

    api = FastAPI()

    async def _fake_db():
        yield _FakeAuthDb()

    api.dependency_overrides[get_db] = _fake_db

    @api.get("/reports/{report_id}/workspace/{asset_path:path}")
    async def workspace_asset(current_user=Depends(get_current_user)):
        return {"user_id": current_user.id}

    @api.get("/charts/{chart_id}/image.png")
    async def chart_image(current_user=Depends(get_current_user)):
        return {"user_id": current_user.id}

    return api


def test_capability_token_rejects_wrong_signing_key(auth_app):
    settings = get_settings()
    bad_token = jwt.encode(
        {
            "typ": REPORT_WORKSPACE_ASSET_TOKEN_TYPE,
            "report_id": 1,
            "tenant_id": 9,
            "user_id": 7,
            "chart_ids": [],
            "document_ids": [],
            "exp": datetime.now(UTC) + timedelta(minutes=5),
        },
        "not-the-real-secret",
        algorithm=settings.ALGORITHM,
    )
    client = TestClient(auth_app)
    client.cookies.set(report_workspace_asset_cookie_name(1), bad_token)
    response = client.get("/reports/1/workspace/index.html")
    assert response.status_code == 401


def test_capability_token_rejects_report_id_mismatch(auth_app):
    token = issue_report_workspace_asset_token(report_id=2, tenant_id=9, user_id=7)
    client = TestClient(auth_app)
    client.cookies.set(report_workspace_asset_cookie_name(2), token)
    response = client.get("/reports/1/workspace/index.html")
    assert response.status_code == 401


def test_embed_capability_token_allows_chart_without_session(auth_app):
    token = issue_report_workspace_asset_token(
        report_id=3,
        tenant_id=9,
        user_id=7,
        chart_ids=[9],
        document_ids=[],
    )
    client = TestClient(auth_app)
    client.cookies.set(report_workspace_embed_cookie_name(3), token)
    response = client.get("/charts/9/image.png")
    assert response.status_code == 200
    assert response.json()["user_id"] == 7


def test_decode_capability_token_enforces_report_id():
    token = issue_report_workspace_asset_token(report_id=2, tenant_id=9, user_id=7)
    assert decode_report_workspace_asset_token(token, expected_report_id=2) == (9, 7)
    assert decode_report_workspace_asset_token(token, expected_report_id=1) is None