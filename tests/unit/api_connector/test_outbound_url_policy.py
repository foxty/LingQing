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
    assert_connector_relative_path,
    build_connector_absolute_url,
    ip_policy_tier_for_connector,
)
from apps.shared.infra.egress.ssrf_policy import validate_outbound_http_url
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
        await validate_outbound_http_url(url, ip_policy_tier=ip_policy_tier_for_connector(False))


@pytest.mark.asyncio
async def test_validate_outbound_http_url_internal_allows_private_host():
    target = await validate_outbound_http_url(
        "http://10.0.0.5/",
        ip_policy_tier=ip_policy_tier_for_connector(True),
    )
    assert target.host == "10.0.0.5"


@pytest.mark.asyncio
async def test_validate_outbound_http_url_internal_still_blocks_metadata():
    with pytest.raises(ValidationError):
        await validate_outbound_http_url(
            "http://169.254.169.254/latest/meta-data/",
            ip_policy_tier=ip_policy_tier_for_connector(True),
        )


@pytest.mark.asyncio
async def test_validate_outbound_http_url_public_blocks_private():
    with pytest.raises(ValidationError):
        await validate_outbound_http_url(
            "http://10.0.0.5/",
            ip_policy_tier=ip_policy_tier_for_connector(False),
        )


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
async def test_send_http_request_delegates_to_outbound_http_request(monkeypatch):
    from apps.shared.tenant.egress_policy import TenantEgressConfig
    from apps.shared.external_systems.api_connector.domain import ApiConnectorDomain

    recorded: dict[str, object] = {}

    async def _fake_outbound_http_request(**kwargs):
        recorded.update(kwargs)
        return 302, {"Location": "http://127.0.0.1:9/internal"}, ""

    monkeypatch.setattr(
        "apps.shared.external_systems.api_connector.execution.outbound_http_request",
        _fake_outbound_http_request,
    )

    connector = ApiConnectorDomain(
        id=1,
        tenant_id=1,
        owner_id=1,
        name="c",
        description=None,
        base_url="https://8.8.8.8",
        allow_internal_traffic=False,
        auth_type="none",
        auth_config={},
        rate_policy=__import__(
            "apps.shared.external_systems.api_connector.domain",
            fromlist=["RatePolicyDomain"],
        ).RatePolicyDomain(),
        schema_source_type="manual",
        schema_source_url=None,
        schema_metadata={},
        schema_last_synced_at=None,
        status="active",
        created_at=__import__("datetime").datetime.now(__import__("datetime").UTC),
        updated_at=__import__("datetime").datetime.now(__import__("datetime").UTC),
    )

    service = ApiConnectorExecutionService(tenant_id=1, db_session=object())
    status, _, _ = await service._send_http_request(
        connector=connector,
        tenant_egress=TenantEgressConfig(),
        method="GET",
        url="https://8.8.8.8/",
        headers={"X-Api-Key": "tenant-secret"},
        query={},
        body=None,
    )
    assert status == 302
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