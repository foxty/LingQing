"""OAuth2 authorize/token URL policy built on ``infra.egress`` SSRF checks."""

from __future__ import annotations

import ipaddress

from apps.shared.common.exceptions import ValidationError
from apps.shared.external_systems.api_connector.outbound_policy import assert_connector_outbound_url_allowed
from apps.shared.infra.egress.profile import IpPolicyTier
from apps.shared.infra.egress.ssrf_policy import (
    parse_http_url,
    validate_outbound_http_url_config,
)
from apps.shared.tenant.egress_policy import TenantEgressConfig


def _is_loopback_authorize_host(host: str) -> bool:
    normalized = host.lower().rstrip(".")
    if normalized == "localhost":
        return True
    try:
        return ipaddress.ip_address(normalized).is_loopback
    except ValueError:
        return False


def validate_oauth_authorize_url_config(url: str) -> None:
    """OAuth2 authorize URL scheme rules plus literal-host SSRF denylist (no DNS)."""
    scheme, host, _, _ = parse_http_url(url)
    if scheme == "http" and not _is_loopback_authorize_host(host):
        raise ValidationError("OAuth authorize_url must use https")
    validate_outbound_http_url_config(url, ip_policy_tier=IpPolicyTier.PUBLIC)


async def assert_oauth_pinned_outbound_url_allowed(url: str, *, field: str) -> None:
    """DNS-aware save-time check for OAuth token/authorize URLs (public tier, pinned destination)."""
    await assert_connector_outbound_url_allowed(
        url,
        allow_internal_traffic=False,
        tenant_egress=TenantEgressConfig(),
        field=field,
    )
