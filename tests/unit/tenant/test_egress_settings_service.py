"""Unit tests for tenant egress settings (internal API connector allowlist)."""

from __future__ import annotations

from uuid import uuid4

import pytest

from apps.config import EnvConfig
from apps.shared.common.exceptions import ResourceNotFoundError, ValidationError
from apps.shared.infra.db.models import Tenant
from apps.tenant_app_service.tenant.egress_settings_service import TenantEgressSettingsService
from apps.tenant_app_service.tenant.schemas import UpdateTenantEgressSettingsRequest


@pytest.mark.asyncio
async def test_get_egress_settings_from_tenant_config(async_db_session):
    suffix = uuid4().hex[:8]
    tenant = Tenant(
        name=f"egress_get_{suffix}",
        slug=f"egress-get-{suffix}",
        config={
            "egress": {
                "internal_connectors_enabled": True,
                "allowed_destination_domains": ["jira.example.corp", "api.tools.local"],
            }
        },
    )
    async_db_session.add(tenant)
    await async_db_session.flush()

    dto = await TenantEgressSettingsService(async_db_session).get_for_tenant(tenant.id)
    assert dto.internal_connectors_enabled is True
    assert dto.allowed_destination_domains == ["jira.example.corp", "api.tools.local"]


@pytest.mark.asyncio
async def test_get_egress_settings_missing_tenant(async_db_session):
    with pytest.raises(ResourceNotFoundError):
        await TenantEgressSettingsService(async_db_session).get_for_tenant(999_999_999)


@pytest.mark.asyncio
async def test_update_egress_settings_normalizes_and_persists(async_db_session):
    suffix = uuid4().hex[:8]
    tenant = Tenant(name=f"egress_upd_{suffix}", slug=f"egress-upd-{suffix}", config={})
    async_db_session.add(tenant)
    await async_db_session.flush()

    service = TenantEgressSettingsService(async_db_session)
    updated = await service.update_for_tenant(
        tenant.id,
        UpdateTenantEgressSettingsRequest(
            internal_connectors_enabled=True,
            allowed_destination_domains=[
                " JIRA.Example.Corp ",
                "jira.example.corp",
                "api.tools.local",
            ],
        ),
    )
    assert updated.internal_connectors_enabled is True
    assert updated.allowed_destination_domains == ["jira.example.corp", "api.tools.local"]

    await async_db_session.refresh(tenant)
    assert tenant.config["egress"]["internal_connectors_enabled"] is True
    assert tenant.config["egress"]["allowed_destination_domains"] == [
        "jira.example.corp",
        "api.tools.local",
    ]


@pytest.mark.asyncio
async def test_update_egress_settings_rejects_url_in_domain_list(async_db_session):
    suffix = uuid4().hex[:8]
    tenant = Tenant(name=f"egress_val_{suffix}", slug=f"egress-val-{suffix}", config={})
    async_db_session.add(tenant)
    await async_db_session.flush()

    with pytest.raises(ValidationError):
        await TenantEgressSettingsService(async_db_session).update_for_tenant(
            tenant.id,
            UpdateTenantEgressSettingsRequest(
                allowed_destination_domains=["https://evil.example.com/path"],
            ),
        )


@pytest.mark.asyncio
async def test_update_egress_settings_max_domains(async_db_session, monkeypatch):
    monkeypatch.setattr(EnvConfig, "TENANT_EGRESS_MAX_DOMAINS", 2)
    suffix = uuid4().hex[:8]
    tenant = Tenant(name=f"egress_max_{suffix}", slug=f"egress-max-{suffix}", config={})
    async_db_session.add(tenant)
    await async_db_session.flush()

    with pytest.raises(ValidationError, match="At most 2 egress domains"):
        await TenantEgressSettingsService(async_db_session).update_for_tenant(
            tenant.id,
            UpdateTenantEgressSettingsRequest(
                allowed_destination_domains=["a.example", "b.example", "c.example"],
            ),
        )


@pytest.mark.asyncio
async def test_update_egress_settings_clear_domains_with_empty_list(async_db_session):
    suffix = uuid4().hex[:8]
    tenant = Tenant(
        name=f"egress_clr_{suffix}",
        slug=f"egress-clr-{suffix}",
        config={
            "egress": {
                "internal_connectors_enabled": True,
                "allowed_destination_domains": ["keep.example"],
            }
        },
    )
    async_db_session.add(tenant)
    await async_db_session.flush()

    updated = await TenantEgressSettingsService(async_db_session).update_for_tenant(
        tenant.id,
        UpdateTenantEgressSettingsRequest(allowed_destination_domains=[]),
    )
    assert updated.allowed_destination_domains == []
    assert updated.internal_connectors_enabled is True