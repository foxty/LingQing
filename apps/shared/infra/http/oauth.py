"""OAuth2 authorize/token URL policy built on shared outbound HTTP validation."""

from __future__ import annotations

import ipaddress

from apps.shared.common.exceptions import ValidationError
from apps.shared.infra.http.outbound_url_policy import (
    parse_http_url,
    validate_outbound_http_url,
    validate_outbound_http_url_config,
)


def _is_loopback_authorize_host(host: str) -> bool:
    normalized = host.lower().rstrip(".")
    if normalized == "localhost":
        return True
    try:
        return ipaddress.ip_address(normalized).is_loopback
    except ValueError:
        return False


def validate_oauth_authorize_url_config(url: str) -> None:
    """OAuth2 authorize URL scheme rules plus literal-host SSRF denylist."""
    scheme, host, _, _ = parse_http_url(url)
    if scheme == "http" and not _is_loopback_authorize_host(host):
        raise ValidationError("OAuth authorize_url must use https")
    validate_outbound_http_url_config(url)


async def validate_oauth_token_url_at_config(url: str) -> None:
    """OAuth2 token URL: DNS-aware config validation before storing connector secrets."""
    await validate_outbound_http_url(url)


async def validate_oauth_authorize_url_at_config(url: str) -> None:
    validate_oauth_authorize_url_config(url)
    await validate_outbound_http_url(url)


def validate_oauth_token_url_config(url: str) -> None:
    validate_outbound_http_url_config(url)