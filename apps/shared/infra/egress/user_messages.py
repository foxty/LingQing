"""User-safe outbound policy messages. No host or IP leakage."""

from __future__ import annotations

from apps.shared.common.exceptions import ValidationError
from apps.shared.infra.egress.errors import OutboundPolicyError, OutboundPolicyErrorCode

OUTBOUND_POLICY_USER_MESSAGES: dict[OutboundPolicyErrorCode, str] = {
    OutboundPolicyErrorCode.PRIVATE_NETWORK_BLOCKED: (
        "This destination is on a private network. "
        "Turn on Allow internal destinations in Settings → Outbound and add the host to Allowed hosts."
    ),
    OutboundPolicyErrorCode.TENANT_ALLOWLIST_HOST: "This host is not on Allowed hosts. Add it in Settings → Outbound.",
    OutboundPolicyErrorCode.TENANT_ALLOWLIST_EMPTY: "This host is not on Allowed hosts. Add it in Settings → Outbound.",
    OutboundPolicyErrorCode.INTERNAL_CONNECTORS_DISABLED: (
        "Turn on Allow internal destinations in Settings → Outbound."
    ),
    OutboundPolicyErrorCode.SSRF_RESTRICTED_ADDRESS: (
        "Outbound access blocked: the target resolves to a restricted network address."
    ),
    OutboundPolicyErrorCode.DNS_RESOLUTION_FAILED: "Outbound target could not be resolved.",
    OutboundPolicyErrorCode.INVALID_URL: "Outbound target URL is invalid.",
    OutboundPolicyErrorCode.INVALID_HOST: "Outbound target is not allowed by the current tenant policy.",
    OutboundPolicyErrorCode.INTERNAL_GATE_REQUIRED: "Outbound target is not allowed by the current tenant policy.",
    OutboundPolicyErrorCode.PROXY_NOT_ENABLED: "Outbound target is not allowed by the current tenant policy.",
}

MEDIA_LOOPBACK_ERROR = (
    "Speech and vision cannot use localhost or 127.0.0.1. "
    "Use a private non-loopback address and allow it in Settings → Outbound."
)
_MEDIA_PRIVATE_ERROR = (
    "This speech or vision endpoint is on a private network. "
    "Turn on Allow internal destinations in Settings → Outbound and add the host to Allowed hosts."
)
_MEDIA_OUTBOUND_MESSAGES: dict[OutboundPolicyErrorCode, str] = {
    OutboundPolicyErrorCode.PRIVATE_NETWORK_BLOCKED: _MEDIA_PRIVATE_ERROR,
    OutboundPolicyErrorCode.INTERNAL_CONNECTORS_DISABLED: _MEDIA_PRIVATE_ERROR,
}


def outbound_policy_user_message(code: OutboundPolicyErrorCode) -> str | None:
    return OUTBOUND_POLICY_USER_MESSAGES.get(code)


def media_outbound_user_message(code: OutboundPolicyErrorCode) -> str | None:
    return _MEDIA_OUTBOUND_MESSAGES.get(code) or outbound_policy_user_message(code)


def clarify_media_outbound_error(exc: OutboundPolicyError) -> ValidationError:
    message = media_outbound_user_message(exc.code)
    if message is None:
        return exc
    return ValidationError(message)
