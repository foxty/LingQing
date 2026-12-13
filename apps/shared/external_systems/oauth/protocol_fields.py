"""Resolve OAuth pack protocol fields for runtime (read path; does not mutate stored auth_config)."""

from __future__ import annotations

from typing import Any

from apps.shared.common.exceptions import ResourceNotFoundError
from apps.shared.external_systems.api_connector.domain import OAuth2AuthConfig
from apps.shared.external_systems.packs.loader import ApiConnectorPackCatalog
from apps.shared.external_systems.packs.versioning import pack_id_from_ref
from apps.shared.infra.oauth.url_policy import http_url_matches_allowed_host_and_path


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


def _apply_fields(
    config: OAuth2AuthConfig,
    fields: dict[str, Any],
    *,
    pkce_hosts: tuple[str, ...],
    pkce_path: str | None,
    token_hosts: tuple[str, ...],
    token_path: str | None,
) -> tuple[tuple[str, ...], str | None, tuple[str, ...], str | None]:
    if not pkce_hosts:
        raw_hosts = fields.get("pkce_exempt_hosts") or []
        pkce_hosts = tuple(str(item) for item in raw_hosts if item)
    if not pkce_path:
        pkce_path = fields.get("pkce_exempt_path")
    if not token_hosts:
        raw_token_hosts = fields.get("token_minimal_body_hosts") or []
        token_hosts = tuple(str(item) for item in raw_token_hosts if item)
    if not token_path:
        token_path = fields.get("token_minimal_body_path")
    return pkce_hosts, pkce_path, token_hosts, token_path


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
        pkce_hosts, pkce_path, token_hosts, token_path = _apply_fields(
            config,
            manifest_fields,
            pkce_hosts=pkce_hosts,
            pkce_path=pkce_path,
            token_hosts=token_hosts,
            token_path=token_path,
        )

    if (not pkce_hosts or not pkce_path or not token_hosts or not token_path) and (
        catalog_fields := _catalog_protocol_fields_for_urls(
            authorize_url=config.authorize_url,
            token_url=config.token_url,
        )
    ):
        pkce_hosts, pkce_path, token_hosts, token_path = _apply_fields(
            config,
            catalog_fields,
            pkce_hosts=pkce_hosts,
            pkce_path=pkce_path,
            token_hosts=token_hosts,
            token_path=token_path,
        )

    return pkce_hosts, pkce_path, token_hosts, token_path
