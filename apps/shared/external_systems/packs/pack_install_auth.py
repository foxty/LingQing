"""Build connector auth config from pack manifests and install-time secrets."""

from __future__ import annotations

from apps.shared.common.exceptions import ValidationError
from apps.shared.external_systems.api_connector.constants import (
    AUTH_TYPE_API_KEY,
    AUTH_TYPE_BASIC,
    AUTH_TYPE_BEARER,
    AUTH_TYPE_NONE,
    AUTH_TYPE_OAUTH2,
)
from apps.shared.external_systems.api_connector.domain import (
    ApiKeyAuthConfig,
    AuthConfig,
    BasicAuthConfig,
    BearerAuthConfig,
    NoAuthConfig,
    OAuth2AuthConfig,
)
from apps.shared.external_systems.api_connector.schemas import InstallPackAuthInput
from apps.shared.external_systems.packs.schemas import ApiConnectorPackManifest


def resolve_pack_install_base_url(
    manifest: ApiConnectorPackManifest,
    install: InstallPackAuthInput,
) -> str:
    override = (install.base_url or "").strip()
    if override:
        return override.rstrip("/")
    if manifest.connector.base_url_overridable:
        raise ValidationError(
            "base_url is required for this pack install (self-hosted or regional API endpoint)"
        )
    return manifest.connector.base_url.rstrip("/")


def build_auth_config_for_pack_install(
    manifest: ApiConnectorPackManifest,
    install: InstallPackAuthInput,
) -> AuthConfig:
    auth_type = manifest.connector.auth_type
    if auth_type == AUTH_TYPE_OAUTH2:
        if manifest.oauth is None:
            raise ValidationError("Pack manifest is missing oauth configuration")
        client_id = (install.client_id or "").strip()
        client_secret = (install.client_secret or "").strip()
        if not client_id or not client_secret:
            raise ValidationError("OAuth client_id and client_secret are required for a new pack install")
        protocol_fields = manifest.oauth.protocol_auth_config_fields()
        return OAuth2AuthConfig(
            authorize_url=manifest.oauth.authorize_url,
            token_url=manifest.oauth.token_url,
            client_id=client_id,
            client_secret=client_secret,
            scopes=list(manifest.oauth.scopes),
            scope_param=manifest.oauth.scope_param,
            redirect_uri=install.redirect_uri,
            token_auth_method=manifest.oauth.token_auth_method,
            token_response_path=manifest.oauth.token_response_path,
            extra_authorize_params=dict(manifest.oauth.extra_authorize_params),
            pkce_exempt_hosts=list(protocol_fields.get("pkce_exempt_hosts") or []),
            pkce_exempt_path=protocol_fields.get("pkce_exempt_path"),
            token_minimal_body_hosts=list(protocol_fields.get("token_minimal_body_hosts") or []),
            token_minimal_body_path=protocol_fields.get("token_minimal_body_path"),
        )

    if auth_type == AUTH_TYPE_API_KEY:
        key_template = manifest.api_key
        key_name = key_template.key_name if key_template is not None else "X-API-Key"
        api_key = (install.api_key or "").strip()
        if not api_key:
            raise ValidationError("api_key is required for a new pack install")
        return ApiKeyAuthConfig(key_name=key_name, api_key=api_key, key_value=api_key)

    if auth_type == AUTH_TYPE_BEARER:
        token = (install.token or "").strip()
        if not token:
            raise ValidationError("token is required for a new pack install")
        return BearerAuthConfig(token=token, access_token=token)

    if auth_type == AUTH_TYPE_BASIC:
        username = (install.username or "").strip()
        password = install.password or ""
        if not username or not password:
            raise ValidationError("username and password are required for a new pack install")
        return BasicAuthConfig(username=username, password=password)

    if auth_type == AUTH_TYPE_NONE:
        return NoAuthConfig()

    raise ValidationError(f"Unsupported pack connector auth_type: {auth_type}")