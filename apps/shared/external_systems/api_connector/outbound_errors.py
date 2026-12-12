"""User-safe messages for API connector outbound failures (no host/IP leakage)."""

from __future__ import annotations

from apps.shared.common.exceptions import ValidationError
from apps.shared.infra.egress.errors import OutboundPolicyErrorCode, outbound_policy_code

_USER_MESSAGES: dict[OutboundPolicyErrorCode, str] = {
    OutboundPolicyErrorCode.PRIVATE_NETWORK_REQUIRES_INTERNAL_CONNECTOR: (
        "Public outbound cannot reach private network targets. "
        "Enable internal traffic for this connector under Outbound access, ensure Settings → Outbound / API "
        "allows internal connectors, and add this host to the allowlist."
    ),
    OutboundPolicyErrorCode.PRIVATE_NETWORK_BLOCKED: (
        "Public outbound cannot reach private network targets. "
        "Enable internal traffic for this connector under Outbound access, ensure Settings → Outbound / API "
        "allows internal connectors, and add this host to the allowlist."
    ),
    OutboundPolicyErrorCode.TENANT_ALLOWLIST_HOST: "Add the target host under Settings → Outbound / API.",
    OutboundPolicyErrorCode.TENANT_ALLOWLIST_EMPTY: "Add the target host under Settings → Outbound / API.",
    OutboundPolicyErrorCode.INTERNAL_CONNECTORS_DISABLED: (
        "Enable internal API connectors under Settings → Outbound / API."
    ),
    OutboundPolicyErrorCode.SSRF_RESTRICTED_ADDRESS: (
        "Outbound access blocked: the target resolves to a restricted network address."
    ),
    OutboundPolicyErrorCode.DNS_RESOLUTION_FAILED: "Outbound target could not be resolved.",
    OutboundPolicyErrorCode.INVALID_URL: "Outbound target URL is invalid.",
    OutboundPolicyErrorCode.INVALID_HOST: "Outbound target is not allowed for the current connector and tenant policy.",
    OutboundPolicyErrorCode.INTERNAL_GATE_REQUIRED: (
        "Outbound target is not allowed for the current connector and tenant policy."
    ),
    OutboundPolicyErrorCode.PROXY_NOT_ENABLED: (
        "Outbound target is not allowed for the current connector and tenant policy."
    ),
}


def user_message_for_outbound_validation(exc: ValidationError, *, allow_internal_traffic: bool) -> str:
    code = outbound_policy_code(exc)
    if code is not None:
        if code == OutboundPolicyErrorCode.PRIVATE_NETWORK_BLOCKED and allow_internal_traffic:
            return _USER_MESSAGES[OutboundPolicyErrorCode.SSRF_RESTRICTED_ADDRESS]
        if code in (
            OutboundPolicyErrorCode.PRIVATE_NETWORK_BLOCKED,
            OutboundPolicyErrorCode.PRIVATE_NETWORK_REQUIRES_INTERNAL_CONNECTOR,
        ):
            if not allow_internal_traffic:
                return _USER_MESSAGES[OutboundPolicyErrorCode.PRIVATE_NETWORK_REQUIRES_INTERNAL_CONNECTOR]
        if code in _USER_MESSAGES:
            return _USER_MESSAGES[code]
    return _legacy_user_message(exc, allow_internal_traffic=allow_internal_traffic)


def _legacy_user_message(exc: ValidationError, *, allow_internal_traffic: bool) -> str:
    """Fallback for non-egress ValidationError strings until all paths use codes."""
    lower = str(exc).lower()
    if not allow_internal_traffic and ("resolves to a disallowed address" in lower or "private network" in lower):
        return _USER_MESSAGES[OutboundPolicyErrorCode.PRIVATE_NETWORK_REQUIRES_INTERNAL_CONNECTOR]
    if "not on the tenant egress allowlist" in lower or "allowlist is empty" in lower:
        return _USER_MESSAGES[OutboundPolicyErrorCode.TENANT_ALLOWLIST_HOST]
    if "internal api connectors are not enabled" in lower:
        return _USER_MESSAGES[OutboundPolicyErrorCode.INTERNAL_CONNECTORS_DISABLED]
    if "resolves to a disallowed address" in lower:
        return _USER_MESSAGES[OutboundPolicyErrorCode.SSRF_RESTRICTED_ADDRESS]
    if lower.startswith("host ") or "://" in lower:
        return _USER_MESSAGES[OutboundPolicyErrorCode.INVALID_HOST]
    return str(exc)
