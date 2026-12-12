"""Outbound HTTP profile types (infra).

Callers build ``OutboundHttpProfile`` in the application layer and invoke
``transport.outbound_http_request``. Reviewer map (not enforced by enum):

- **Assembled destination** — Final URL is built from tenant/agent inputs (e.g. API connector
  ``base_url`` + operation path). Use SSRF tier + ``InternalEgressGate`` when DNS pins private
  addresses + caller path rules.
- **Pinned destination** — Host is fixed by integration code or admin config (OAuth, Drive, skills,
  Databricks). Each module validates its own allowlist before HTTP I/O; no tenant egress UI list.
- **Non-HTTP** — SQL/native drivers and in-cluster services bypass this stack.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

from apps.shared.infra.egress.errors import OutboundPolicyError, OutboundPolicyErrorCode


class IpPolicyTier(StrEnum):
    """SSRF IP denylist tier for HTTP outbound validation."""

    PUBLIC = "public"
    INTERNAL = "internal"


def host_matches_allowlist(host: str, allowed: tuple[str, ...]) -> bool:
    normalized = host.lower().rstrip(".")
    for entry in allowed:
        rule = entry.lower().rstrip(".")
        if not rule:
            continue
        if rule.startswith("."):
            suffix = rule[1:]
            if normalized == suffix or normalized.endswith(rule):
                return True
        if normalized == rule:
            return True
    return False


@dataclass(frozen=True)
class InternalEgressGate:
    """Tenant internal-connector gate passed in by the application layer.

    Enforced at HTTP transport when the request resolves to at least one private
    address (internal tier); public-resolution hosts skip allowlist checks.
    """

    enabled: bool
    domain_rules: tuple[str, ...] = ()

    def assert_permitted(self, host: str | None, *, field: str = "host") -> None:
        if not self.enabled:
            raise OutboundPolicyError(OutboundPolicyErrorCode.INTERNAL_CONNECTORS_DISABLED)
        if not host:
            raise OutboundPolicyError(OutboundPolicyErrorCode.INVALID_HOST, f"Invalid {field}: missing host")
        normalized_host = host.lower().rstrip(".")
        if not self.domain_rules:
            raise OutboundPolicyError(OutboundPolicyErrorCode.TENANT_ALLOWLIST_EMPTY)
        if not host_matches_allowlist(normalized_host, self.domain_rules):
            raise OutboundPolicyError(
                OutboundPolicyErrorCode.TENANT_ALLOWLIST_HOST,
                f"Host {normalized_host} is not on the tenant egress allowlist",
            )


@dataclass(frozen=True)
class OutboundHttpProfile:
    ip_policy_tier: IpPolicyTier = IpPolicyTier.PUBLIC
    internal_gate: InternalEgressGate | None = None
    use_proxy: bool = False
