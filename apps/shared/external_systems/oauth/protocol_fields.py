"""Resolve OAuth pack protocol fields for runtime (read path; does not mutate stored auth_config)."""

from __future__ import annotations

from typing import Any

from apps.shared.common.exceptions import ResourceNotFoundError
from apps.shared.external_systems.api_connector.domain import OAuth2AuthConfig
from apps.shared.external_systems.packs.loader import ApiConnectorPackCatalog
from apps.shared.external_systems.packs.versioning import pack_id_from_ref
from apps.shared.infra.oauth.url_policy import http_url_matches_allowed_host_and_path

# Pack-owned OAuth protocol variants. Never taken from a client payload: honoring them would let a
# tenant drop PKCE (or shrink the token body) for an IdP they control by simply declaring it.
PROTOCOL_AUTH_CONFIG_KEYS = frozenset(
    {
        "pkce_exempt_hosts",
        "pkce_exempt_path",
        "token_minimal_body_hosts",
        "token_minimal_body_path",
    }
)


def strip_client_supplied_protocol_fields(auth_config: dict[str, Any]) -> dict[str, Any]:
    """Drop pack-owned protocol keys from a client payload before it reaches the service.

    Packs are the only writer: pack install and ``sync_pack_oauth_from_manifest`` set these fields.
    Dropping rather than rejecting keeps a GET → PATCH round-trip of ``auth_config`` working.
    """
    if not PROTOCOL_AUTH_CONFIG_KEYS.intersection(auth_config):
        return auth_config
    return {key: value for key, value in auth_config.items() if key not in PROTOCOL_AUTH_CONFIG_KEYS}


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


def _catalog_protocol_fields_for_urls(
    *,
    authorize_url: str,
    token_url: str,
) -> dict[str, Any] | None:
    """Match installed/manual connectors to a pack manifest by exact host + path rules."""
    for manifest in ApiConnectorPackCatalog().list():
        oauth = manifest.oauth
        if oauth is None:
            continue
        fields = oauth.protocol_auth_config_fields()
        pkce_hosts = fields.get("pkce_exempt_hosts") or []
        pkce_path = fields.get("pkce_exempt_path") or ""
        token_hosts = fields.get("token_minimal_body_hosts") or []
        token_path = fields.get("token_minimal_body_path") or ""
        if not pkce_hosts or not token_hosts or not token_path:
            continue
        if http_url_matches_allowed_host_and_path(
            authorize_url,
            allowed_hosts=pkce_hosts,
            allowed_path=pkce_path,
        ) and http_url_matches_allowed_host_and_path(
            token_url,
            allowed_hosts=token_hosts,
            allowed_path=token_path,
        ):
            return fields
    return None


def _normalize_fields(
    fields: dict[str, Any],
) -> tuple[tuple[str, ...], str | None, tuple[str, ...], str | None]:
    pkce_hosts = tuple(str(item) for item in (fields.get("pkce_exempt_hosts") or []) if item)
    pkce_path = fields.get("pkce_exempt_path")
    token_hosts = tuple(str(item) for item in (fields.get("token_minimal_body_hosts") or []) if item)
    token_path = fields.get("token_minimal_body_path")
    return pkce_hosts, pkce_path, token_hosts, token_path


def resolve_oauth_protocol_fields(
    config: OAuth2AuthConfig,
    *,
    pack_ref: str | None = None,
) -> tuple[tuple[str, ...], str | None, tuple[str, ...], str | None]:
    """Effective PKCE-exempt and minimal token body hosts/paths for OAuth runtime.

    Only pack-authored data is authoritative: the installed manifest (``pack_ref``) first, then a
    catalog match on the configured URLs for connectors created before packs carried these fields.
    Values persisted on ``auth_config`` are deliberately ignored — a tenant-writable row must not be
    able to exempt its own IdP from PKCE or the standard token body.
    """
    manifest_fields = _manifest_protocol_fields(pack_ref)
    if manifest_fields:
        resolved = _normalize_fields(manifest_fields)
        if all(resolved):
            return resolved

    catalog_fields = _catalog_protocol_fields_for_urls(
        authorize_url=config.authorize_url,
        token_url=config.token_url,
    )
    if catalog_fields:
        return _normalize_fields(catalog_fields)

    return (), None, (), None
