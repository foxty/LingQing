"""Identity provider adapters.

v1 ships a single generic OIDC adapter (Authorization Code + PKCE, OIDC
discovery, JWKS). Adding a new OIDC IdP is configuration, not code. Non-OIDC
IdPs later add a new provider_type and a new adapter implementing
`IdentityProvider`.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol
from urllib.parse import urlencode

from apps.shared.common.exceptions import AuthenticationError, ValidationError
from apps.shared.infra.logging import get_logger
from apps.tenant_app_service.sso.domain import (
    PROVIDER_TYPE_OIDC,
    ExtractedIdentity,
    ProviderConfig,
    validate_provider_type,
)
from apps.tenant_app_service.sso.jwt_verify import verify_id_token
from apps.tenant_app_service.sso.outbound_http import sso_http_get_json, sso_http_post_form
from apps.tenant_app_service.sso.outbound_url import validate_oidc_discovery_url_configs

logger = get_logger(__name__)


class IdentityProvider(Protocol):
    """Stable broker interface. New adapters implement this."""

    provider_type: str

    def build_authorize_url(
        self,
        *,
        config: ProviderConfig,
        redirect_uri: str,
        state: str,
        nonce: str,
        code_challenge: str,
        code_challenge_method: str = "S256",
    ) -> str: ...

    async def discovery(self, *, config: ProviderConfig) -> OidcDiscovery: ...

    async def exchange_code(
        self,
        *,
        config: ProviderConfig,
        redirect_uri: str,
        code: str,
        code_verifier: str,
    ) -> dict: ...

    async def extract_identity(
        self,
        *,
        config: ProviderConfig,
        token_response: dict,
        expected_nonce: str,
    ) -> ExtractedIdentity: ...


@dataclass
class OidcDiscovery:
    authorization_endpoint: str
    token_endpoint: str
    userinfo_endpoint: str | None
    jwks_uri: str | None
    issuer: str


async def fetch_discovery(config: ProviderConfig) -> OidcDiscovery:
    """Fetch OIDC discovery doc, or build from explicit overrides."""
    if config.authorize_endpoint and config.token_endpoint and config.userinfo_endpoint and config.jwks_uri:
        discovery = OidcDiscovery(
            authorization_endpoint=config.authorize_endpoint,
            token_endpoint=config.token_endpoint,
            userinfo_endpoint=config.userinfo_endpoint,
            jwks_uri=config.jwks_uri,
            issuer=config.issuer,
        )
        validate_oidc_discovery_url_configs(
            issuer=discovery.issuer,
            authorization_endpoint=discovery.authorization_endpoint,
            token_endpoint=discovery.token_endpoint,
            userinfo_endpoint=discovery.userinfo_endpoint,
            jwks_uri=discovery.jwks_uri,
        )
        return discovery

    url = config.issuer.rstrip("/") + "/.well-known/openid-configuration"
    status, doc = await sso_http_get_json(url, field="issuer")
    if status != 200 or not isinstance(doc, dict):
        raise AuthenticationError(
            f"OIDC discovery failed: {status}",
            {"code": "SSO_DISCOVERY_FAILED"},
        )
    doc_issuer = doc.get("issuer")
    if doc_issuer and doc_issuer != config.issuer:
        raise AuthenticationError(
            "OIDC discovery issuer does not match configured issuer",
            {"code": "SSO_ISSUER_MISMATCH"},
        )
    discovery = OidcDiscovery(
        authorization_endpoint=config.authorize_endpoint or doc["authorization_endpoint"],
        token_endpoint=config.token_endpoint or doc["token_endpoint"],
        userinfo_endpoint=config.userinfo_endpoint or doc.get("userinfo_endpoint"),
        jwks_uri=config.jwks_uri or doc.get("jwks_uri"),
        issuer=config.issuer,
    )
    validate_oidc_discovery_url_configs(
        issuer=discovery.issuer,
        authorization_endpoint=discovery.authorization_endpoint,
        token_endpoint=discovery.token_endpoint,
        userinfo_endpoint=discovery.userinfo_endpoint,
        jwks_uri=discovery.jwks_uri,
    )
    return discovery


class OidcAdapter:
    """Generic OIDC Authorization Code + PKCE adapter."""

    provider_type = PROVIDER_TYPE_OIDC

    async def discovery(self, *, config: ProviderConfig) -> OidcDiscovery:
        return await fetch_discovery(config)

    def build_authorize_url(
        self,
        *,
        config: ProviderConfig,
        redirect_uri: str,
        state: str,
        nonce: str,
        code_challenge: str,
        code_challenge_method: str = "S256",
    ) -> str:
        # We need discovery for the authorize endpoint. To keep this sync,
        # callers should pre-fetch discovery and pass authorize_endpoint via
        # config.authorize_endpoint. If not set, raise a clear error.
        if not config.authorize_endpoint:
            raise ValidationError(
                "authorize_endpoint must be pre-fetched via discovery before building the URL",
                {"code": "SSO_DISCOVERY_REQUIRED"},
            )
        params: dict[str, str] = {
            "response_type": "code",
            "client_id": config.client_id,
            "redirect_uri": redirect_uri,
            "state": state,
            "nonce": nonce,
            "scope": " ".join(config.scopes),
            "code_challenge": code_challenge,
            "code_challenge_method": code_challenge_method,
        }
        # extra_authorize_params cannot override protected keys
        protected = {"response_type", "client_id", "redirect_uri", "state", "code_challenge", "code_challenge_method"}
        for k, v in config.extra_authorize_params.items():
            if k in protected or k == "scope":
                continue
            params[k] = v
        return f"{config.authorize_endpoint}?{urlencode(params)}"

    async def exchange_code(
        self,
        *,
        config: ProviderConfig,
        redirect_uri: str,
        code: str,
        code_verifier: str,
    ) -> dict:
        if not config.token_endpoint:
            raise ValidationError(
                "token_endpoint must be pre-fetched via discovery before exchange",
                {"code": "SSO_DISCOVERY_REQUIRED"},
            )
        data = {
            "grant_type": "authorization_code",
            "code": code,
            "redirect_uri": redirect_uri,
            "client_id": config.client_id,
            "client_secret": config.client_secret,
            "code_verifier": code_verifier,
        }
        status, body = await sso_http_post_form(config.token_endpoint, field="token_endpoint", data=data)
        if status != 200 or not isinstance(body, dict):
            logger.warning("OIDC token exchange failed: %s %s", status, body)
            raise AuthenticationError(
                "OIDC token exchange failed",
                {"code": "SSO_TOKEN_EXCHANGE_FAILED", "status": status},
            )
        return body

    async def extract_identity(
        self,
        *,
        config: ProviderConfig,
        token_response: dict,
        expected_nonce: str,
    ) -> ExtractedIdentity:
        id_token = token_response.get("id_token")
        if not id_token:
            raise AuthenticationError(
                "OIDC token response missing id_token",
                {"code": "SSO_MISSING_ID_TOKEN"},
            )
        if not config.jwks_uri:
            raise AuthenticationError(
                "jwks_uri must be configured before validating id_token",
                {"code": "SSO_MISSING_JWKS_URI"},
            )

        payload = await verify_id_token(
            id_token=id_token,
            jwks_uri=config.jwks_uri,
            issuer=config.issuer,
            client_id=config.client_id,
        )

        if payload.get("nonce") != expected_nonce:
            raise AuthenticationError("id_token nonce mismatch", {"code": "SSO_NONCE_MISMATCH"})

        subject = payload.get("sub")
        if not subject:
            raise AuthenticationError("id_token missing sub", {"code": "SSO_MISSING_SUB"})
        email = payload.get("email")
        # Optionally fetch userinfo for email if not in id_token
        if not email and config.userinfo_endpoint and token_response.get("access_token"):
            try:
                status, userinfo = await sso_http_get_json(
                    config.userinfo_endpoint,
                    field="userinfo_endpoint",
                    headers={"Authorization": f"Bearer {token_response['access_token']}"},
                )
                if status == 200 and isinstance(userinfo, dict):
                    email = userinfo.get("email") or email
            except Exception as exc:  # noqa: BLE001
                logger.warning("userinfo fetch failed: %s", exc)

        return ExtractedIdentity(
            external_subject=str(subject),
            email=email.lower() if isinstance(email, str) else None,
            display_name=payload.get("name"),
        )


def get_adapter(provider_type: str) -> IdentityProvider:
    """Look up adapter by provider_type. Unknown types fail closed."""
    validate_provider_type(provider_type)
    if provider_type == PROVIDER_TYPE_OIDC:
        return OidcAdapter()
    # Unreachable due to validate_provider_type
    raise ValidationError(
        f"No adapter for provider_type: {provider_type}",
        {"code": "SSO_NO_ADAPTER"},
    )
