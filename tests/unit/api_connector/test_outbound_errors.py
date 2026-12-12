from apps.shared.infra.egress.errors import OutboundPolicyError, OutboundPolicyErrorCode
from apps.shared.external_systems.api_connector.outbound_errors import user_message_for_outbound_validation


def test_public_maps_private_blocked_without_host_leak():
    exc = OutboundPolicyError(
        OutboundPolicyErrorCode.PRIVATE_NETWORK_BLOCKED,
        "Host internal.example resolves to a disallowed address",
    )
    msg = user_message_for_outbound_validation(exc, allow_internal_traffic=False)
    assert "internal.example" not in msg
    assert "internal" in msg.lower()


def test_internal_generic_restricted_message():
    exc = OutboundPolicyError(
        OutboundPolicyErrorCode.SSRF_RESTRICTED_ADDRESS,
        "Host x resolves to a disallowed address",
    )
    msg = user_message_for_outbound_validation(exc, allow_internal_traffic=True)
    assert "x" not in msg
    assert "restricted" in msg.lower()