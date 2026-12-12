"""Stable error codes for outbound HTTP policy (SSRF, tenant gate)."""

from __future__ import annotations

from enum import StrEnum

from apps.shared.common.exceptions import ValidationError


class OutboundPolicyErrorCode(StrEnum):
    PRIVATE_NETWORK_REQUIRES_INTERNAL_CONNECTOR = "outbound.private_network_requires_internal_connector"
    PRIVATE_NETWORK_BLOCKED = "outbound.private_network_blocked"
    SSRF_RESTRICTED_ADDRESS = "outbound.ssrf_restricted_address"
    TENANT_ALLOWLIST_HOST = "outbound.tenant_allowlist_host"
    TENANT_ALLOWLIST_EMPTY = "outbound.tenant_allowlist_empty"
    INTERNAL_CONNECTORS_DISABLED = "outbound.internal_connectors_disabled"
    INTERNAL_GATE_REQUIRED = "outbound.internal_gate_required"
    DNS_RESOLUTION_FAILED = "outbound.dns_resolution_failed"
    INVALID_URL = "outbound.invalid_url"
    PROXY_NOT_ENABLED = "outbound.proxy_not_enabled"
    INVALID_HOST = "outbound.invalid_host"


class OutboundPolicyError(ValidationError):
    """Validation failure with a stable ``code`` for user-facing mapping."""

    def __init__(
        self,
        code: OutboundPolicyErrorCode,
        message: str | None = None,
        *,
        details: dict | None = None,
    ) -> None:
        self.code = code
        payload = {**(details or {}), "code": code.value}
        super().__init__(message or code.value, details=payload)


def outbound_policy_code(exc: ValidationError) -> OutboundPolicyErrorCode | None:
    if isinstance(exc, OutboundPolicyError):
        return exc.code
    raw = exc.details.get("code") if exc.details else None
    if not raw:
        return None
    try:
        return OutboundPolicyErrorCode(raw)
    except ValueError:
        return None
