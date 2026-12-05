"""SSRF policy tests for API connector outbound HTTP."""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock
from urllib.parse import urlparse

import aiohttp
import pytest

from apps.shared.common.domain.actor import ActorContext
from apps.shared.common.exceptions import ValidationError
from apps.shared.external_systems.api_connector.execution import ApiConnectorExecutionService
from apps.shared.external_systems.api_connector.outbound_url_policy import (
    OutboundHttpTarget,
    assert_connector_relative_path,
    build_connector_absolute_url,
    validate_outbound_http_url,
)
from apps.shared.external_systems.api_connector.service import ApiConnectorService
from apps.shared.infra.db.models import Tenant, User


@pytest.mark.parametrize(
    "url",
    [
        "http://10.0.0.5/",
        "http://0.0.0.0:8000/",
        "http://[::ffff:10.0.0.5]/",
        "http://100.100.100.200/",
        "http://169.254.169.254/latest/meta-data/",
    ],
)
@pytest.mark.asyncio
async def test_validate_outbound_http_url_rejects_disallowed_targets(url: str):
    with pytest.raises(ValidationError):
        await validate_outbound_http_url(url)


@pytest.mark.parametrize(
    "path",
    [
        "http://169.254.169.254/latest/meta-data/",
        "//169.254.169.254/latest/meta-data/",
    ],
)
def test_assert_connector_relative_path_rejects_absolute_overrides(path: str):
    with pytest.raises(ValidationError):
        assert_connector_relative_path(path, field="path_template")


@pytest.mark.asyncio
async def test_path_param_absolute_url_rejected_at_render():
    with pytest.raises(ValidationError):
        ApiConnectorExecutionService._render_path(
            "/orders/{id}",
            {"id": "http://169.254.169.254/latest/meta-data/"},
        )


def test_render_path_accepts_email_path_parameter():
    rendered = ApiConnectorExecutionService._render_path(
        "/users/{email}",
        {"email": "john@example.com"},
    )
    assert rendered == "/users/john@example.com"


def test_build_connector_absolute_url_preserves_base_host_for_email_path():
    url = build_connector_absolute_url("https://api.partner.example", "/users/john@example.com")
    assert urlparse(url).hostname == "api.partner.example"
    assert url.endswith("/users/john@example.com")


@pytest.mark.asyncio
async def test_create_connector_rejects_ssrf_schema_source_url(async_db_session):
    tenant_user = await _seed_tenant_user(async_db_session)
    service = ApiConnectorService(tenant_id=tenant_user["tenant"].id, db_session=async_db_session)
    with pytest.raises(ValidationError):
        await service.create_connector(
            owner_id=tenant_user["user"].id,
            name="ssrf-schema",
            description=None,
            base_url="https://8.8.8.8",
            auth_type="none",
            auth_config={},
            rate_policy=None,
            schema_source_type="openapi_url",
            schema_source_url="http://169.254.169.254/openapi.json",
        )


@pytest.mark.asyncio
async def test_create_connector_rejects_ssrf_login_endpoint(async_db_session):
    tenant_user = await _seed_tenant_user(async_db_session)
    service = ApiConnectorService(tenant_id=tenant_user["tenant"].id, db_session=async_db_session)
    with pytest.raises(ValidationError):
        await service.create_connector(
            owner_id=tenant_user["user"].id,
            name="ssrf-login",
            description=None,
            base_url="https://8.8.8.8",
            auth_type="custom",
            auth_config={
                "login_endpoint": "http://169.254.169.254/login",
                "login_payload_template": {},
                "token_extraction": {"token": "token"},
                "request_headers": {"Authorization": "Bearer {token}"},
                "extra_config": {"username": "u", "password": "p"},
            },
            rate_policy=None,
            schema_source_type="manual",
            schema_source_url=None,
        )


@pytest.mark.asyncio
async def test_add_manual_operation_rejects_ssrf_path_template(async_db_session):
    tenant_user = await _seed_tenant_user(async_db_session)
    service = ApiConnectorService(tenant_id=tenant_user["tenant"].id, db_session=async_db_session)
    actor = tenant_user["actor"]
    connector = await service.create_connector(
        owner_id=tenant_user["user"].id,
        name="ssrf-path-template",
        description=None,
        base_url="https://8.8.8.8",
        auth_type="none",
        auth_config={},
        rate_policy=None,
        schema_source_type="manual",
        schema_source_url=None,
    )
    with pytest.raises(ValidationError):
        await service.add_manual_operation_for_actor(
            connector_id=connector.id,
            actor=actor,
            method="GET",
            path_template="http://169.254.169.254/latest/meta-data/",
            operation_id="evil",
            summary="evil",
            description=None,
            tags=[],
            request_schema={"type": "object"},
            response_schema={"type": "object"},
        )


def test_build_connector_absolute_url_blocks_url_override():
    with pytest.raises(ValidationError):
        build_connector_absolute_url("https://example.com/", "http://169.254.169.254/x")


@pytest.mark.parametrize(
    "path_template",
    [
        "/users/../admin",
        "/../../admin",
        "/users/%2e%2e/admin",
        "/users/%2E%2E/admin",
    ],
)
def test_assert_connector_relative_path_rejects_dot_segments(path_template: str):
    with pytest.raises(ValidationError):
        assert_connector_relative_path(path_template, field="path_template")


@pytest.mark.asyncio
async def test_add_manual_operation_rejects_dot_dot_path_template(async_db_session):
    tenant_user = await _seed_tenant_user(async_db_session)
    service = ApiConnectorService(tenant_id=tenant_user["tenant"].id, db_session=async_db_session)
    actor = tenant_user["actor"]
    connector = await service.create_connector(
        owner_id=tenant_user["user"].id,
        name="dotdot-path-template",
        description=None,
        base_url="https://8.8.8.8",
        auth_type="none",
        auth_config={},
        rate_policy=None,
        schema_source_type="manual",
        schema_source_url=None,
    )
    with pytest.raises(ValidationError):
        await service.add_manual_operation_for_actor(
            connector_id=connector.id,
            actor=actor,
            method="GET",
            path_template="/users/../admin",
            operation_id="evil",
            summary="evil",
            description=None,
            tags=[],
            request_schema={"type": "object"},
            response_schema={"type": "object"},
        )


def test_render_path_rejects_traversal_in_path_parameter():
    with pytest.raises(ValidationError):
        ApiConnectorExecutionService._render_path(
            "/users/{id}",
            {"id": "../../admin/delete"},
        )


def test_build_connector_absolute_url_rejects_escape_after_normalization():
    base = "https://api.partner.example/api/v1"
    with pytest.raises(ValidationError):
        build_connector_absolute_url(base, "users/../../admin/delete")


def test_build_connector_absolute_url_legal_path_unchanged():
    base = "https://api.partner.example/api/v1"
    url = build_connector_absolute_url(base, "/users/7")
    assert url == "https://api.partner.example/api/v1/users/7"


@pytest.mark.asyncio
async def test_send_http_request_does_not_follow_redirects(monkeypatch):
    recorded: dict[str, object] = {}
    request_count = 0

    class _FakeResponse:
        status = 302

        headers = {"Location": "http://127.0.0.1:9/internal"}

        async def text(self):
            return ""

        async def json(self, content_type=None):
            raise ValueError("no json")

        async def __aenter__(self):
            return self

        async def __aexit__(self, exc_type, exc, tb):
            return False

    class _FakeSession:
        def __init__(self, *args, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, exc_type, exc, tb):
            return False

        def request(self, **kwargs):
            nonlocal request_count
            request_count += 1
            recorded.update(kwargs)

            class _Ctx:
                async def __aenter__(self_inner):
                    return _FakeResponse()

                async def __aexit__(self_inner, exc_type, exc, tb):
                    return False

            return _Ctx()

    target = OutboundHttpTarget(url="https://8.8.8.8/", host="8.8.8.8", port=443, pinned_ips=("8.8.8.8",))
    monkeypatch.setattr(
        "apps.shared.external_systems.api_connector.execution.validate_outbound_http_url",
        AsyncMock(return_value=target),
    )
    fake_connector = MagicMock()
    fake_connector.close = AsyncMock()
    monkeypatch.setattr(
        "apps.shared.external_systems.api_connector.execution.outbound_connector_for_target",
        lambda _target: fake_connector,
    )
    monkeypatch.setattr(aiohttp, "ClientSession", _FakeSession)

    service = ApiConnectorExecutionService(tenant_id=1, db_session=object())
    status, _, _ = await service._send_http_request(
        method="GET",
        url="https://8.8.8.8/",
        headers={"X-Api-Key": "tenant-secret"},
        query={},
        body=None,
    )
    assert status == 302
    assert recorded.get("allow_redirects") is False
    assert request_count == 1
    assert recorded.get("headers", {}).get("X-Api-Key") == "tenant-secret"


async def _seed_tenant_user(async_db_session):
    tenant = Tenant(name="tenant_ssrf_policy", slug="tenant_ssrf_policy", config=None)
    async_db_session.add(tenant)
    await async_db_session.flush()
    user = User(
        username="ssrf_tester",
        email=None,
        hashed_password="hashed",
        role="admin",
        tenant_id=tenant.id,
    )
    async_db_session.add(user)
    await async_db_session.flush()
    actor = ActorContext(tenant_id=tenant.id, user_id=user.id, user_role=user.role)
    return {"tenant": tenant, "user": user, "actor": actor}