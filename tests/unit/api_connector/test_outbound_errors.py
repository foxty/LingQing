from apps.shared.external_systems.api_connector.outbound_errors import user_message_for_outbound_validation
from apps.shared.infra.egress.errors import OutboundPolicyError, OutboundPolicyErrorCode


def test_public_maps_private_blocked_without_host_leak():
    exc = OutboundPolicyError(
        OutboundPolicyErrorCode.PRIVATE_NETWORK_BLOCKED,
        "Host internal.example resolves to a disallowed address",
    )
    msg = user_message_for_outbound_validation(exc, allow_internal_traffic=False)
    assert "internal.example" not in msg
    assert "internal" in msg.lower()
    assert "Allowed hosts" in msg


def test_internal_generic_restricted_message():
    exc = OutboundPolicyError(
        OutboundPolicyErrorCode.SSRF_RESTRICTED_ADDRESS,
        "Host x resolves to a disallowed address",
    )
    msg = user_message_for_outbound_validation(exc, allow_internal_traffic=True)
    assert "x" not in msg
    assert "restricted" in msg.lower()


def test_allowlist_and_internal_disabled_messages_use_outbound_settings():
    allowlist = user_message_for_outbound_validation(
        OutboundPolicyError(OutboundPolicyErrorCode.TENANT_ALLOWLIST_HOST, "Host secret.internal is not allowed"),
        allow_internal_traffic=True,
    )
    disabled = user_message_for_outbound_validation(
        OutboundPolicyError(OutboundPolicyErrorCode.INTERNAL_CONNECTORS_DISABLED),
        allow_internal_traffic=True,
    )
    assert "secret.internal" not in allowlist
    assert "Allowed hosts" in allowlist
    assert "Allow internal destinations" in disabled
