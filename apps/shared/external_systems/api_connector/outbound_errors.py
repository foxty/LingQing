"""User-safe messages for API connector outbound failures (no host/IP leakage)."""

from __future__ import annotations

from apps.shared.common.exceptions import ValidationError
from apps.shared.infra.egress.errors import OutboundPolicyErrorCode, outbound_policy_code
from apps.shared.infra.egress.user_messages import outbound_policy_user_message

_CONNECTOR_PRIVATE_MESSAGE = (
    "Public outbound cannot reach private network targets. "
    "Enable internal traffic for this connector, turn on Allow internal destinations in Settings → Outbound, "
    "and add this host to Allowed hosts."
)
_CONNECTOR_INTERNAL_DISABLED = "Turn on Allow internal destinations under Settings → Outbound."
_CONNECTOR_POLICY_DENIED = "Outbound target is not allowed for the current connector and tenant policy."


def user_message_for_outbound_validation(exc: ValidationError, *, allow_internal_traffic: bool) -> str:
    code = outbound_policy_code(exc)
    if code is not None:
        if code == OutboundPolicyErrorCode.PRIVATE_NETWORK_BLOCKED and allow_internal_traffic:
            return outbound_policy_user_message(OutboundPolicyErrorCode.SSRF_RESTRICTED_ADDRESS) or str(exc)
        if code in (
            OutboundPolicyErrorCode.PRIVATE_NETWORK_BLOCKED,
            OutboundPolicyErrorCode.PRIVATE_NETWORK_REQUIRES_INTERNAL_CONNECTOR,
        ):
            if not allow_internal_traffic:
                return _CONNECTOR_PRIVATE_MESSAGE
        if code == OutboundPolicyErrorCode.INTERNAL_CONNECTORS_DISABLED:
            return _CONNECTOR_INTERNAL_DISABLED
        if code in (
            OutboundPolicyErrorCode.INVALID_HOST,
            OutboundPolicyErrorCode.INTERNAL_GATE_REQUIRED,
            OutboundPolicyErrorCode.PROXY_NOT_ENABLED,
        ):
            return _CONNECTOR_POLICY_DENIED
        message = outbound_policy_user_message(code)
        if message is not None:
            return message
    return _legacy_user_message(exc, allow_internal_traffic=allow_internal_traffic)


def _legacy_user_message(exc: ValidationError, *, allow_internal_traffic: bool) -> str:
    """Fallback for non-egress ValidationError strings until all paths use codes."""
    lower = str(exc).lower()
    restricted = outbound_policy_user_message(OutboundPolicyErrorCode.SSRF_RESTRICTED_ADDRESS) or str(exc)
    allowlist = outbound_policy_user_message(OutboundPolicyErrorCode.TENANT_ALLOWLIST_HOST) or str(exc)
    if not allow_internal_traffic and ("resolves to a disallowed address" in lower or "private network" in lower):
        return _CONNECTOR_PRIVATE_MESSAGE
    if "not on the tenant egress allowlist" in lower or "allowlist is empty" in lower:
        return allowlist
    if "internal api connectors are not enabled" in lower:
        return _CONNECTOR_INTERNAL_DISABLED
    if "resolves to a disallowed address" in lower:
        return restricted
    if lower.startswith("host ") or "://" in lower:
        return _CONNECTOR_POLICY_DENIED
    return str(exc)
