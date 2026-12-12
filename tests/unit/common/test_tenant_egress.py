"""Tenant egress allowlist helpers."""

from __future__ import annotations

import pytest

from apps.shared.tenant.egress_policy import (
    TenantEgressConfig,
    host_matches_egress_allowlist,
    normalize_egress_domain_entry,
    tenant_egress_from_config,
)
from apps.shared.common.exceptions import ValidationError


def test_host_matches_exact_and_suffix():
    allowed = ("jira-api.example.com", ".example.corp")
    assert host_matches_egress_allowlist("jira-api.example.com", allowed)
    assert host_matches_egress_allowlist("tool.example.corp", allowed)
    assert not host_matches_egress_allowlist("evil.example.com", allowed)


def test_normalize_egress_domain_entry_rejects_url():
    with pytest.raises(ValidationError):
        normalize_egress_domain_entry("https://bad.example.com/path")


def test_tenant_egress_from_config():
    cfg = tenant_egress_from_config(
        {
            "egress": {
                "internal_connectors_enabled": True,
                "allowed_destination_domains": ["Jira.Example.COM"],
            }
        }
    )
    assert cfg.internal_connectors_enabled is True
    assert cfg.allowed_destination_domains == ("jira.example.com",)


def test_assert_host_allowed_when_enabled():
    cfg = TenantEgressConfig(
        internal_connectors_enabled=True,
        allowed_destination_domains=("jira.internal",),
    )
    cfg.assert_host_allowed("jira.internal")
    with pytest.raises(ValidationError):
        cfg.assert_host_allowed("other.internal")