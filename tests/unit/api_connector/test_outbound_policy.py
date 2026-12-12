from unittest.mock import AsyncMock

import pytest

from apps.shared.external_systems.api_connector.outbound_policy import assert_connector_outbound_url_allowed
from apps.shared.infra.egress.errors import OutboundPolicyError, OutboundPolicyErrorCode
from apps.shared.infra.egress.ssrf_policy import OutboundHttpTarget
from apps.shared.tenant.egress_policy import TenantEgressConfig


@pytest.mark.asyncio
async def test_public_resolution_passes_without_internal_flag(monkeypatch):
    target = OutboundHttpTarget(url="https://cdn.example/spec.json", host="cdn.example", port=443, pinned_ips=("93.184.216.34",))
    monkeypatch.setattr(
        "apps.shared.external_systems.api_connector.outbound_policy.validate_outbound_http_url",
        AsyncMock(return_value=target),
    )
    await assert_connector_outbound_url_allowed(
        "https://cdn.example/spec.json",
        allow_internal_traffic=False,
        tenant_egress=TenantEgressConfig(),
    )


@pytest.mark.asyncio
async def test_private_resolution_requires_internal_flag(monkeypatch):
    async def _validate(url, *, ip_policy_tier, resolve_dns=True):
        from apps.shared.infra.egress.profile import IpPolicyTier

        if ip_policy_tier == IpPolicyTier.PUBLIC:
            raise OutboundPolicyError(OutboundPolicyErrorCode.PRIVATE_NETWORK_BLOCKED)
        return OutboundHttpTarget(url=url, host="jira.internal", port=443, pinned_ips=("10.0.0.1",))

    monkeypatch.setattr(
        "apps.shared.external_systems.api_connector.outbound_policy.validate_outbound_http_url",
        _validate,
    )
    with pytest.raises(OutboundPolicyError) as exc_info:
        await assert_connector_outbound_url_allowed(
            "https://jira.internal/rest/openapi.json",
            allow_internal_traffic=False,
            tenant_egress=TenantEgressConfig(
                internal_connectors_enabled=True,
                allowed_destination_domains=("jira.internal",),
            ),
        )
    assert exc_info.value.code == OutboundPolicyErrorCode.PRIVATE_NETWORK_REQUIRES_INTERNAL_CONNECTOR


@pytest.mark.asyncio
async def test_private_resolution_passes_with_flag_and_allowlist(monkeypatch):
    async def _validate(url, *, ip_policy_tier, resolve_dns=True):
        from apps.shared.infra.egress.profile import IpPolicyTier

        if ip_policy_tier == IpPolicyTier.PUBLIC:
            raise OutboundPolicyError(OutboundPolicyErrorCode.PRIVATE_NETWORK_BLOCKED)
        return OutboundHttpTarget(url=url, host="jira.internal", port=443, pinned_ips=("10.0.0.1",))

    monkeypatch.setattr(
        "apps.shared.external_systems.api_connector.outbound_policy.validate_outbound_http_url",
        _validate,
    )
    await assert_connector_outbound_url_allowed(
        "https://jira.internal/rest/openapi.json",
        allow_internal_traffic=True,
        tenant_egress=TenantEgressConfig(
            internal_connectors_enabled=True,
            allowed_destination_domains=("jira.internal",),
        ),
    )