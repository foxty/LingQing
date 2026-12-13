"""OAuth2 API request/response schema symmetry for protocol variant fields."""

from __future__ import annotations

from apps.shared.external_systems.api_connector.adapters import auth_config_to_dict, connector_domain_to_response
from apps.shared.external_systems.api_connector.domain import OAuth2AuthConfig
from apps.shared.external_systems.api_connector.schemas import ApiConnectorUpdateRequest
from apps.shared.external_systems.packs.loader import ApiConnectorPackCatalog


def test_get_auth_config_round_trips_through_update_request_schema():
    manifest = ApiConnectorPackCatalog().get("intercom")
    protocol = manifest.oauth.protocol_auth_config_fields()
    config = OAuth2AuthConfig(
        authorize_url=manifest.oauth.authorize_url,
        token_url=manifest.oauth.token_url,
        client_id="cid",
        client_secret="sec",
        scopes=[],
        **protocol,
    )
    response = connector_domain_to_response(
        _minimal_connector_domain(auth_config=config),
    )
    get_auth = dict(response.auth_config)
    assert "pkce_exempt_hosts" in get_auth
    assert "token_minimal_body_hosts" in get_auth
    get_auth["auth_method"] = "oauth2"
    for stale in ("access_token", "refresh_token", "token_type", "expires_at"):
        get_auth.pop(stale, None)

    payload = ApiConnectorUpdateRequest(auth_config=get_auth)
    assert payload.auth_config is not None
    dumped = payload.auth_config.model_dump()
    assert dumped["pkce_exempt_hosts"] == protocol["pkce_exempt_hosts"]
    assert dumped["token_minimal_body_path"] == protocol["token_minimal_body_path"]


def _minimal_connector_domain(*, auth_config: OAuth2AuthConfig):
    from datetime import UTC, datetime

    from apps.shared.external_systems.api_connector.domain import (
        ApiConnectorDomain,
        ExecutionRulesDomain,
        RatePolicyDomain,
    )

    now = datetime.now(UTC)
    base = ApiConnectorDomain(
        id=1,
        tenant_id=1,
        owner_id=1,
        name="intercom",
        description=None,
        base_url="https://api.intercom.io",
        auth_type="oauth2",
        auth_config=auth_config,
        rate_policy=RatePolicyDomain(),
        schema_source_type="manual",
        schema_source_url=None,
        schema_metadata={},
        schema_last_synced_at=None,
        status="active",
        created_at=now,
        updated_at=now,
        execution_rules=ExecutionRulesDomain(),
    )
    _ = auth_config_to_dict(auth_config)
    return base