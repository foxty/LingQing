"""Tenant egress settings (control plane) for internal API connectors.

Persisted on ``tenants.config.egress``. Consumed at runtime by api_connector execution
Runtime mapping to infra: ``api_connector.outbound_url_policy.outbound_profile_for_connector`` → ``infra.egress.transport``.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any
from urllib.parse import urlparse

from apps.shared.common.exceptions import ValidationError
from apps.shared.infra.egress.errors import OutboundPolicyError, OutboundPolicyErrorCode
from apps.shared.infra.egress.profile import host_matches_allowlist

_MAX_LABEL_LEN = 253


@dataclass(frozen=True)
class TenantEgressConfig:
    internal_connectors_enabled: bool = False
    allowed_destination_domains: tuple[str, ...] = ()

    def assert_internal_connectors_allowed(self) -> None:
        if not self.internal_connectors_enabled:
            raise OutboundPolicyError(OutboundPolicyErrorCode.INTERNAL_CONNECTORS_DISABLED)

    def assert_host_allowed(self, host: str | None, *, field: str = "base_url") -> None:
        if not host:
            raise OutboundPolicyError(OutboundPolicyErrorCode.INVALID_HOST, f"Invalid {field}: missing host")
        normalized_host = host.lower().rstrip(".")
        if not self.allowed_destination_domains:
            raise OutboundPolicyError(OutboundPolicyErrorCode.TENANT_ALLOWLIST_EMPTY)
        if not host_matches_allowlist(normalized_host, self.allowed_destination_domains):
            raise OutboundPolicyError(
                OutboundPolicyErrorCode.TENANT_ALLOWLIST_HOST,
                f"Host {normalized_host} is not on the tenant egress allowlist",
            )


def tenant_egress_from_config(config: dict[str, Any] | None) -> TenantEgressConfig:
    if not config:
        return TenantEgressConfig()
    raw = config.get("egress")
    if not isinstance(raw, dict):
        return TenantEgressConfig()
    enabled = bool(raw.get("internal_connectors_enabled"))
    domains_raw = raw.get("allowed_destination_domains")
    domains: list[str] = []
    if isinstance(domains_raw, list):
        for item in domains_raw:
            if isinstance(item, str) and item.strip():
                domains.append(item.strip().lower())
    return TenantEgressConfig(
        internal_connectors_enabled=enabled,
        allowed_destination_domains=tuple(domains),
    )


def normalize_egress_domain_entry(value: str) -> str:
    segment = value.strip().lower()
    if not segment:
        raise ValidationError("Egress domain entry cannot be empty")
    if "://" in segment or "/" in segment:
        raise ValidationError("Egress domain must be a hostname or suffix (e.g. jira.example.com or .example.corp)")
    if segment.startswith("*.") or segment.endswith("*"):
        raise ValidationError("Use a leading dot for suffix match (e.g. .example.corp), not wildcards")
    parsed = urlparse(f"https://{segment.lstrip('.')}")
    host = parsed.hostname
    if not host:
        raise ValidationError(f"Invalid egress domain: {value}")
    if len(host) > _MAX_LABEL_LEN:
        raise ValidationError(f"Egress domain too long: {value}")
    if segment.startswith("."):
        return segment
    return host


def host_matches_egress_allowlist(host: str, allowed: tuple[str, ...]) -> bool:
    """Alias for settings validation; matches infra ``host_matches_allowlist``."""
    return host_matches_allowlist(host, allowed)


def merge_unique_egress_domains(existing: tuple[str, ...], incoming: list[str]) -> tuple[str, ...]:
    seen: set[str] = set()
    merged: list[str] = []
    for item in (*existing, *incoming):
        normalized = item.lower().rstrip(".")
        if normalized in seen:
            continue
        seen.add(normalized)
        merged.append(normalized)
    return tuple(merged)
