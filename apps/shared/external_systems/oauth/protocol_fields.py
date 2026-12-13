"""Resolve OAuth pack protocol fields for runtime (read path; does not mutate stored auth_config)."""

from __future__ import annotations

from typing import Any
from urllib.parse import urlsplit

from apps.shared.common.exceptions import ResourceNotFoundError
from apps.shared.external_systems.api_connector.domain import OAuth2AuthConfig
from apps.shared.external_systems.packs.loader import ApiConnectorPackCatalog
from apps.shared.external_systems.packs.versioning import pack_id_from_ref

_INTERCOM_AUTHORIZE_PATH = "/oauth"
_INTERCOM_EAGLE_TOKEN_PATH = "/auth/eagle/token"


def legacy_intercom_authorize_pkce_exempt(authorize_url: str) -> tuple[tuple[str, ...], str] | None:
    """URL-only Intercom authorize exemption (pre-pack / manual connectors; matches main)."""
    parts = urlsplit(authorize_url) if "://" in authorize_url else None
    if parts is None:
        return None
    host = (parts.hostname or "").lower().rstrip(".")
    if not host.endswith("intercom.com"):
        return None
    if parts.path.rstrip("/") != _INTERCOM_AUTHORIZE_PATH:
        return None
    return ((host,), _INTERCOM_AUTHORIZE_PATH)


def legacy_intercom_token_minimal_body(token_url: str) -> tuple[tuple[str, ...], str] | None:
    """URL-only Intercom eagle token minimal body (matches main ``_is_intercom_eagle_token_url``)."""
    parts = urlsplit(token_url) if "://" in token_url else None
    if parts is None:
        return None
    if parts.path.rstrip("/") != _INTERCOM_EAGLE_TOKEN_PATH:
        return None
    host = (parts.hostname or "").lower().rstrip(".")
    if not host:
        return None
    return ((host,), _INTERCOM_EAGLE_TOKEN_PATH)


def _manifest_protocol_fields(pack_ref: str | None) -> dict[str, Any] | None:
    pack_id = pack_id_from_ref(pack_ref)
    if not pack_id:
        return None
    try:
        manifest = ApiConnectorPackCatalog().get(pack_id)
    except ResourceNotFoundError:
        return None
    if manifest.oauth is None:
        return None
    return manifest.oauth.protocol_auth_config_fields()


def resolve_oauth_protocol_fields(
    config: OAuth2AuthConfig,
    *,
    pack_ref: str | None = None,
) -> tuple[tuple[str, ...], str | None, tuple[str, ...], str | None]:
    """Effective PKCE-exempt and minimal token body hosts/paths for OAuth runtime."""
    pkce_hosts = tuple(config.pkce_exempt_hosts or ())
    pkce_path = config.pkce_exempt_path
    token_hosts = tuple(config.token_minimal_body_hosts or ())
    token_path = config.token_minimal_body_path

    manifest_fields = _manifest_protocol_fields(pack_ref)
    if manifest_fields:
        if not pkce_hosts:
            raw_hosts = manifest_fields.get("pkce_exempt_hosts") or []
            pkce_hosts = tuple(str(item) for item in raw_hosts if item)
        if not pkce_path:
            pkce_path = manifest_fields.get("pkce_exempt_path")

        if not token_hosts:
            raw_token_hosts = manifest_fields.get("token_minimal_body_hosts") or []
            token_hosts = tuple(str(item) for item in raw_token_hosts if item)
        if not token_path:
            token_path = manifest_fields.get("token_minimal_body_path")

    if not pkce_hosts or not pkce_path:
        legacy = legacy_intercom_authorize_pkce_exempt(config.authorize_url)
        if legacy:
            pkce_hosts, pkce_path = legacy

    if not token_hosts or not token_path:
        legacy = legacy_intercom_token_minimal_body(config.token_url)
        if legacy:
            token_hosts, token_path = legacy

    return pkce_hosts, pkce_path, token_hosts, token_path
