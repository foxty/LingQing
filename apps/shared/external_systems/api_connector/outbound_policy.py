"""Resolution-aware outbound validation for API connector URLs (save + runtime policy)."""

from __future__ import annotations

from urllib.parse import urlparse

from apps.shared.infra.egress.errors import OutboundPolicyError, OutboundPolicyErrorCode
from apps.shared.infra.egress.profile import IpPolicyTier
from apps.shared.infra.egress.ssrf_policy import validate_outbound_http_url, validate_outbound_http_url_config
from apps.shared.tenant.egress_policy import TenantEgressConfig


async def assert_connector_outbound_url_allowed(
    url: str,
    *,
    allow_internal_traffic: bool,
    tenant_egress: TenantEgressConfig | None = None,
    field: str = "URL",
) -> None:
    """Validate connector outbound URL using resolution, connector mode, and tenant egress.

    - Public-resolution targets: standard (public tier) SSRF checks only.
    - Private-resolution targets: require internal connector, tenant internal enabled,
      and host on tenant allowlist, then internal-tier SSRF checks.
    """
    egress = tenant_egress or TenantEgressConfig()
    validate_outbound_http_url_config(url, ip_policy_tier=IpPolicyTier.PUBLIC)

    try:
        await validate_outbound_http_url(url, ip_policy_tier=IpPolicyTier.PUBLIC)
        return
    except OutboundPolicyError as exc:
        if exc.code == OutboundPolicyErrorCode.DNS_RESOLUTION_FAILED:
            return
        if exc.code != OutboundPolicyErrorCode.PRIVATE_NETWORK_BLOCKED:
            raise

    if not allow_internal_traffic:
        raise OutboundPolicyError(OutboundPolicyErrorCode.PRIVATE_NETWORK_REQUIRES_INTERNAL_CONNECTOR)

    egress.assert_internal_connectors_allowed()
    egress.assert_host_allowed(urlparse(url).hostname, field=field)
    await validate_outbound_http_url(url, ip_policy_tier=IpPolicyTier.INTERNAL)
