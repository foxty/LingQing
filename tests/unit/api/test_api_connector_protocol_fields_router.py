"""Connector write endpoints must not forward pack-owned OAuth protocol fields."""

from __future__ import annotations

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from apps.shared.core.auth import get_current_user
from apps.shared.core.exception_handlers import register_exception_handlers
from apps.shared.infra.db.session import get_db
from apps.shared.schemas.user import UserDTO
from apps.tenant_app_service.routers import api_connectors

_PROTOCOL_FIELDS = {
    "pkce_exempt_hosts": ["idp.corp.example"],
    "pkce_exempt_path": "/oauth2/authorize",
    "token_minimal_body_hosts": ["idp.corp.example"],
    "token_minimal_body_path": "/oauth2/token",
}
_OAUTH_AUTH_CONFIG = {
    "auth_method": "oauth2",
    "authorize_url": "https://idp.corp.example/oauth2/authorize",
    "token_url": "https://idp.corp.example/oauth2/token",
    "client_id": "cid",
    "client_secret": "sec",
}


@pytest.fixture
def calls(monkeypatch):
    recorded: dict[str, dict] = {}

    class _FakeService:
        async def create_connector(self, **kwargs):
            recorded["create"] = kwargs
            return _connector_response(auth_config={})

        async def update_connector_for_actor(self, **kwargs):
            recorded["update"] = kwargs
            return _connector_response(auth_config={})

    async def _fake_service(db, tenant_id):
        del db, tenant_id
        return _FakeService()

    monkeypatch.setattr(api_connectors, "_service", _fake_service)

    api = FastAPI()
    register_exception_handlers(api)
    api.include_router(api_connectors.router)

    async def _fake_user():
        return UserDTO(id=1, username="admin", role="admin", tenant_id=1, tenant_name="t1")

    async def _fake_db():
        yield object()

    api.dependency_overrides[get_current_user] = _fake_user
    api.dependency_overrides[get_db] = _fake_db
    return TestClient(api), recorded


def test_create_strips_client_supplied_protocol_fields(calls):
    client, recorded = calls
    response = client.post(
        "/api-connectors",
        json={
            "name": "tenant-idp",
            "base_url": "https://idp.corp.example",
            "auth_type": "oauth2",
            "credential_mode": "user",
            "auth_config": {**_OAUTH_AUTH_CONFIG, **_PROTOCOL_FIELDS},
            "schema_source_type": "manual",
        },
    )
    assert response.status_code == 201
    sent = recorded["create"]["auth_config"]
    assert sent["authorize_url"] == _OAUTH_AUTH_CONFIG["authorize_url"]
    for key in _PROTOCOL_FIELDS:
        assert key not in sent


def test_update_strips_client_supplied_protocol_fields(calls):
    client, recorded = calls
    response = client.patch(
        "/api-connectors/1",
        json={"auth_config": {**_OAUTH_AUTH_CONFIG, **_PROTOCOL_FIELDS}},
    )
    assert response.status_code == 200
    sent = recorded["update"]["auth_config"]
    assert sent["token_url"] == _OAUTH_AUTH_CONFIG["token_url"]
    for key in _PROTOCOL_FIELDS:
        assert key not in sent


def _connector_response(*, auth_config: dict) -> dict:
    return {
        "id": 1,
        "tenant_id": 1,
        "owner_id": 1,
        "name": "tenant-idp",
        "description": None,
        "base_url": "https://idp.corp.example",
        "allow_internal_traffic": False,
        "auth_type": "oauth2",
        "auth_config": auth_config,
        "rate_policy": {},
        "schema_source_type": "manual",
        "schema_source_url": None,
        "schema_metadata": {},
        "schema_last_synced_at": None,
        "status": "active",
        "created_at": "2026-12-13T00:00:00Z",
        "updated_at": "2026-12-13T00:00:00Z",
    }
