"""Shared outbound policy user messages."""

from apps.shared.infra.egress.errors import OutboundPolicyError, OutboundPolicyErrorCode
from apps.shared.infra.egress.user_messages import (
    clarify_media_outbound_error,
    media_outbound_user_message,
    outbound_policy_user_message,
)


def test_shared_allowlist_message_has_no_host_leak():
    message = outbound_policy_user_message(OutboundPolicyErrorCode.TENANT_ALLOWLIST_HOST)
    assert message is not None
    assert "Allowed hosts" in message
    assert "internal.example" not in message


def test_media_messages_override_private_network():
    private = media_outbound_user_message(OutboundPolicyErrorCode.PRIVATE_NETWORK_BLOCKED)
    assert private is not None and "speech or vision" in private


def test_media_restricted_address_uses_shared_message():
    restricted = media_outbound_user_message(OutboundPolicyErrorCode.SSRF_RESTRICTED_ADDRESS)
    assert restricted == outbound_policy_user_message(OutboundPolicyErrorCode.SSRF_RESTRICTED_ADDRESS)
    assert restricted is not None and "restricted" in restricted
    assert "127.0.0.1" not in restricted


def test_media_falls_back_to_shared_dns_and_allowlist_messages():
    assert media_outbound_user_message(OutboundPolicyErrorCode.DNS_RESOLUTION_FAILED) == outbound_policy_user_message(
        OutboundPolicyErrorCode.DNS_RESOLUTION_FAILED
    )
    assert media_outbound_user_message(OutboundPolicyErrorCode.TENANT_ALLOWLIST_HOST) == outbound_policy_user_message(
        OutboundPolicyErrorCode.TENANT_ALLOWLIST_HOST
    )


def test_clarify_media_outbound_error_maps_private_and_allowlist():
    private = clarify_media_outbound_error(OutboundPolicyError(OutboundPolicyErrorCode.PRIVATE_NETWORK_BLOCKED))
    assert "private network" in str(private)
    allowlist = clarify_media_outbound_error(OutboundPolicyError(OutboundPolicyErrorCode.TENANT_ALLOWLIST_HOST))
    assert "Allowed hosts" in str(allowlist)


def test_clarify_media_outbound_error_uses_shared_fallback():
    exc = OutboundPolicyError(OutboundPolicyErrorCode.PROXY_NOT_ENABLED, "proxy disabled")
    clarified = clarify_media_outbound_error(exc)
    assert "tenant policy" in str(clarified).lower()
    assert "proxy disabled" not in str(clarified)
