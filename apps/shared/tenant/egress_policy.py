"""Tenant egress settings (control plane) for internal destinations.

Persisted on ``tenants.config.egress``. Consumed at runtime by api_connector execution
and by STT/vision ``OutboundHttpProfile`` calls.
Runtime mapping to infra: ``outbound_profile_for_tenant_egress`` /
``api_connector.outbound_url_policy.outbound_profile_for_connector`` → ``infra.egress.transport``.
"""

from __future__ import annotations

import ipaddress
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlparse

from apps.shared.common.exceptions import ValidationError
from apps.shared.infra.egress.errors import OutboundPolicyError, OutboundPolicyErrorCode
from apps.shared.infra.egress.profile import (
    InternalEgressGate,
    IpPolicyTier,
    OutboundHttpProfile,
    host_matches_allowlist,
)
from apps.shared.infra.egress.ssrf_policy import validate_outbound_http_url
from apps.shared.infra.egress.user_messages import MEDIA_LOOPBACK_ERROR, clarify_media_outbound_error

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


def outbound_profile_for_tenant_egress(egress: TenantEgressConfig | None) -> OutboundHttpProfile:
    """Public tier unless the tenant enabled internal destinations."""
    cfg = egress or TenantEgressConfig()
    if not cfg.internal_connectors_enabled:
        return OutboundHttpProfile()
    return OutboundHttpProfile(
        ip_policy_tier=IpPolicyTier.INTERNAL,
        internal_gate=InternalEgressGate(enabled=True, domain_rules=cfg.allowed_destination_domains),
    )


def _media_url_host_is_loopback(url: str) -> bool:
    host = (urlparse(url).hostname or "").lower().rstrip(".")
    if host == "localhost":
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


async def prepare_media_outbound_profile(url: str, egress: TenantEgressConfig | None) -> OutboundHttpProfile:
    """Reject loopback/restricted media URLs, then return the tenant outbound profile."""
    try:
        await validate_outbound_http_url(url, ip_policy_tier=IpPolicyTier.INTERNAL)
    except OutboundPolicyError as exc:
        if exc.code == OutboundPolicyErrorCode.SSRF_RESTRICTED_ADDRESS and _media_url_host_is_loopback(url):
            raise ValidationError(MEDIA_LOOPBACK_ERROR) from exc
        if exc.code != OutboundPolicyErrorCode.DNS_RESOLUTION_FAILED:
            raise clarify_media_outbound_error(exc) from exc
    return outbound_profile_for_tenant_egress(egress)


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
