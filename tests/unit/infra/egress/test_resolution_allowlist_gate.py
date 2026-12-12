"""Resolution-aware tenant allowlist for internal HTTP egress tier."""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock

import pytest

from apps.shared.common.exceptions import ValidationError
from apps.shared.infra.egress import transport
from apps.shared.infra.egress.profile import InternalEgressGate, IpPolicyTier, OutboundHttpProfile
from apps.shared.infra.egress.ssrf_policy import OutboundHttpTarget, pinned_ips_require_tenant_allowlist


def test_pinned_ips_require_allowlist_public_tier():
    assert not pinned_ips_require_tenant_allowlist(("10.0.0.1",), ip_policy_tier=IpPolicyTier.PUBLIC)


def test_pinned_ips_require_allowlist_internal_private():
    assert pinned_ips_require_tenant_allowlist(("10.0.0.1",), ip_policy_tier=IpPolicyTier.INTERNAL)
    assert pinned_ips_require_tenant_allowlist(
        ("93.184.216.34", "10.0.0.2"),
        ip_policy_tier=IpPolicyTier.INTERNAL,
    )


def test_pinned_ips_require_allowlist_internal_public_only():
    assert not pinned_ips_require_tenant_allowlist(
        ("93.184.216.34",),
        ip_policy_tier=IpPolicyTier.INTERNAL,
    )


def test_pinned_ips_require_allowlist_internal_empty_pins():
    assert pinned_ips_require_tenant_allowlist((), ip_policy_tier=IpPolicyTier.INTERNAL)


@pytest.mark.asyncio
async def test_transport_skips_allowlist_when_internal_resolves_public(monkeypatch):
    target = OutboundHttpTarget(
        url="https://dac-static.example.com/spec.json",
        host="dac-static.example.com",
        port=443,
        pinned_ips=("93.184.216.34",),
    )
    monkeypatch.setattr(transport, "validate_outbound_http_url", AsyncMock(return_value=target))

    gate = MagicMock(spec=InternalEgressGate)
    profile = OutboundHttpProfile(
        ip_policy_tier=IpPolicyTier.INTERNAL,
        internal_gate=gate,
    )

    mock_response = MagicMock()
    mock_response.text = AsyncMock(return_value="")
    mock_response.json = AsyncMock(side_effect=ValueError)
    mock_response.status = 200
    mock_response.headers = {}

    mock_session_request = MagicMock()
    mock_session_request.__aenter__ = AsyncMock(return_value=mock_response)
    mock_session_request.__aexit__ = AsyncMock(return_value=None)

    mock_session = MagicMock()
    mock_session.request = MagicMock(return_value=mock_session_request)
    mock_session.__aenter__ = AsyncMock(return_value=mock_session)
    mock_session.__aexit__ = AsyncMock(return_value=None)

    monkeypatch.setattr(transport.aiohttp, "ClientSession", MagicMock(return_value=mock_session))
    monkeypatch.setattr(transport, "aiohttp_connector_for_target", MagicMock(return_value=AsyncMock()))

    await transport.outbound_http_request(
        profile=profile,
        method="GET",
        url="https://dac-static.example.com/spec.json",
        headers={},
        query={},
        body=None,
        timeout_ms=5000,
    )

    gate.assert_permitted.assert_not_called()


@pytest.mark.asyncio
async def test_transport_enforces_allowlist_when_internal_resolves_private(monkeypatch):
    target = OutboundHttpTarget(
        url="https://jira.internal.example/rest/api/2/issue",
        host="jira.internal.example",
        port=443,
        pinned_ips=("10.1.2.3",),
    )
    monkeypatch.setattr(transport, "validate_outbound_http_url", AsyncMock(return_value=target))

    gate = InternalEgressGate(enabled=True, domain_rules=("jira.internal.example",))
    profile = OutboundHttpProfile(
        ip_policy_tier=IpPolicyTier.INTERNAL,
        internal_gate=gate,
    )

    mock_response = MagicMock()
    mock_response.text = AsyncMock(return_value="{}")
    mock_response.json = AsyncMock(return_value={})
    mock_response.status = 200
    mock_response.headers = {}

    mock_session_request = MagicMock()
    mock_session_request.__aenter__ = AsyncMock(return_value=mock_response)
    mock_session_request.__aexit__ = AsyncMock(return_value=None)

    mock_session = MagicMock()
    mock_session.request = MagicMock(return_value=mock_session_request)
    mock_session.__aenter__ = AsyncMock(return_value=mock_session)
    mock_session.__aexit__ = AsyncMock(return_value=None)

    close_mock = AsyncMock()
    monkeypatch.setattr(transport.aiohttp, "ClientSession", MagicMock(return_value=mock_session))
    monkeypatch.setattr(transport, "aiohttp_connector_for_target", MagicMock(return_value=close_mock))

    await transport.outbound_http_request(
        profile=profile,
        method="GET",
        url="https://jira.internal.example/rest/api/2/issue",
        headers={},
        query={},
        body=None,
        timeout_ms=5000,
    )

    close_mock.close.assert_awaited()


@pytest.mark.asyncio
async def test_transport_blocks_private_resolve_when_host_not_on_allowlist(monkeypatch):
    target = OutboundHttpTarget(
        url="https://jira.internal.example/rest/api/2/issue",
        host="jira.internal.example",
        port=443,
        pinned_ips=("10.1.2.3",),
    )
    monkeypatch.setattr(transport, "validate_outbound_http_url", AsyncMock(return_value=target))

    gate = InternalEgressGate(enabled=True, domain_rules=("other.example.com",))
    profile = OutboundHttpProfile(
        ip_policy_tier=IpPolicyTier.INTERNAL,
        internal_gate=gate,
    )

    from apps.shared.infra.egress.errors import OutboundPolicyError

    with pytest.raises(OutboundPolicyError):
        await transport.outbound_http_request(
            profile=profile,
            method="GET",
            url="https://jira.internal.example/rest/api/2/issue",
            headers={},
            query={},
            body=None,
            timeout_ms=5000,
        )
