"""Egress profile behavior."""

import pytest

from apps.shared.infra.egress.errors import OutboundPolicyError
from apps.shared.infra.egress.profile import InternalEgressGate, IpPolicyTier, OutboundHttpProfile, host_matches_allowlist


def test_host_matches_allowlist_exact_and_suffix():
    rules = ("jira.example.com", ".corp.internal")
    assert host_matches_allowlist("jira.example.com", rules)
    assert host_matches_allowlist("api.corp.internal", rules)
    assert not host_matches_allowlist("evil.com", rules)


def test_internal_gate_requires_enabled_and_host():
    gate = InternalEgressGate(enabled=False, domain_rules=("jira.example.com",))
    with pytest.raises(OutboundPolicyError, match="internal_connectors_disabled"):
        gate.assert_permitted("jira.example.com")

    gate_ok = InternalEgressGate(enabled=True, domain_rules=("jira.example.com",))
    gate_ok.assert_permitted("jira.example.com")
    with pytest.raises(OutboundPolicyError) as exc_info:
        gate_ok.assert_permitted("other.example.com")
    assert exc_info.value.code.value == "outbound.tenant_allowlist_host"


def test_outbound_profile_defaults_public():
    p = OutboundHttpProfile()
    assert p.ip_policy_tier == IpPolicyTier.PUBLIC
    assert p.use_proxy is False