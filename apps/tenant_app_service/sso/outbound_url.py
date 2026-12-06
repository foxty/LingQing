"""SSO outbound URL validation (reuses API connector DAI-12 policy)."""

from __future__ import annotations

from urllib.parse import urlparse

from apps.shared.common.exceptions import ValidationError
from apps.shared.external_systems.api_connector.outbound_url_policy import (
    validate_outbound_http_url,
    validate_outbound_http_url_config,
)

_ALLOWED_JWT_ALGORITHMS: frozenset[str] = frozenset(
    {
        "RS256",
        "RS384",
        "RS512",
        "ES256",
        "ES384",
        "ES512",
        "PS256",
        "PS384",
        "PS512",
    }
)


def allowed_oidc_jwt_algorithms() -> frozenset[str]:
    return _ALLOWED_JWT_ALGORITHMS


def _require_https(url: str, *, field: str) -> None:
    parsed = urlparse(url.strip())
    if parsed.scheme != "https":
        raise ValidationError(
            f"{field} must use https",
            {"code": "SSO_HTTPS_REQUIRED", "field": field},
        )


def validate_sso_outbound_url_config(url: str, *, field: str) -> None:
    """Provider config time: https + literal-IP denylist (no DNS)."""
    _require_https(url, field=field)
    try:
        validate_outbound_http_url_config(url)
    except ValidationError as exc:
        raise ValidationError(
            str(exc),
            {"code": "SSO_OUTBOUND_URL_BLOCKED", "field": field},
        ) from exc


async def validate_sso_outbound_url(url: str, *, field: str) -> None:
    """Request time: https, denylist, and DNS resolution checks."""
    _require_https(url, field=field)
    try:
        await validate_outbound_http_url(url)
    except ValidationError as exc:
        raise ValidationError(
            str(exc),
            {"code": "SSO_OUTBOUND_URL_BLOCKED", "field": field},
        ) from exc


def validate_provider_config_urls(config: dict) -> None:
    """Validate issuer and any explicit OIDC endpoint overrides."""
    issuer = (config.get("issuer") or "").strip()
    if not issuer:
        raise ValidationError("issuer is required", {"code": "SSO_HTTPS_REQUIRED", "field": "issuer"})
    validate_sso_outbound_url_config(issuer, field="issuer")
    for field in ("authorize_endpoint", "token_endpoint", "userinfo_endpoint", "jwks_uri"):
        value = config.get(field)
        if value:
            validate_sso_outbound_url_config(str(value).strip(), field=field)


async def validate_oidc_discovery_urls(
    *,
    issuer: str,
    authorization_endpoint: str,
    token_endpoint: str,
    userinfo_endpoint: str | None,
    jwks_uri: str | None,
) -> None:
    """Validate URLs returned from discovery before use."""
    discovery_url = issuer.rstrip("/") + "/.well-known/openid-configuration"
    await validate_sso_outbound_url(discovery_url, field="issuer")
    await validate_sso_outbound_url(authorization_endpoint, field="authorization_endpoint")
    await validate_sso_outbound_url(token_endpoint, field="token_endpoint")
    if userinfo_endpoint:
        await validate_sso_outbound_url(userinfo_endpoint, field="userinfo_endpoint")
    if not jwks_uri:
        raise ValidationError(
            "OIDC discovery missing jwks_uri",
            {"code": "SSO_MISSING_JWKS_URI"},
        )
    await validate_sso_outbound_url(jwks_uri, field="jwks_uri")