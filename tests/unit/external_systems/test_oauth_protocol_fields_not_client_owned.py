"""PKCE / token-body exemptions are pack-owned, never taken from a client payload."""

from __future__ import annotations

import pytest

from apps.shared.external_systems.api_connector.domain import OAuth2AuthConfig
from apps.shared.external_systems.api_connector.service import ApiConnectorService
from apps.shared.external_systems.oauth.flow import ApiConnectorOAuthTarget
from apps.shared.external_systems.oauth.protocol_fields import (
    resolve_oauth_protocol_fields,
    strip_client_supplied_protocol_fields,
)
from apps.shared.infra.oauth import build_authorize_url

_REDIRECT = "https://api.example.test/integrations/oauth/callback"
_TENANT_IDP_AUTHORIZE = "https://idp.corp.example/oauth2/authorize"
_TENANT_IDP_TOKEN = "https://idp.corp.example/oauth2/token"
_INTERCOM_AUTHORIZE = "https://app.intercom.com/oauth"
_INTERCOM_TOKEN = "https://api.intercom.io/auth/eagle/token"


def _tenant_idp_config() -> OAuth2AuthConfig:
    """A row that declares itself exempt from PKCE for an IdP the tenant controls."""
    return OAuth2AuthConfig(
        authorize_url=_TENANT_IDP_AUTHORIZE,
        token_url=_TENANT_IDP_TOKEN,
        client_id="cid",
        client_secret="sec",
        pkce_exempt_hosts=["idp.corp.example"],
        pkce_exempt_path="/oauth2/authorize",
        token_minimal_body_hosts=["idp.corp.example"],
        token_minimal_body_path="/oauth2/token",
    )


def test_declared_exemption_on_own_idp_is_ignored():
    spec = ApiConnectorOAuthTarget.spec_from_connector_config(_tenant_idp_config(), pack_ref=None)
    assert spec.pkce_exempt_hosts == ()
    assert spec.token_minimal_body_path is None

    url = build_authorize_url(
        spec.authorize_url,
        client_id=spec.client_id,
        redirect_uri=_REDIRECT,
        state="st",
        code_challenge="challenge",
        pkce_exempt_hosts=spec.pkce_exempt_hosts,
        pkce_exempt_path=spec.pkce_exempt_path,
    )
    assert "code_challenge=challenge" in url
    assert "response_type=code" in url


def test_declared_exemption_does_not_override_intercom_pack_rules():
    """A row cannot widen the pack's rule to another host by rewriting its stored fields."""
    config = OAuth2AuthConfig(
        authorize_url=_INTERCOM_AUTHORIZE,
        token_url=_INTERCOM_TOKEN,
        client_id="cid",
        client_secret="sec",
        pkce_exempt_hosts=["attacker.example"],
        pkce_exempt_path="/oauth",
        token_minimal_body_hosts=["attacker.example"],
        token_minimal_body_path="/auth/eagle/token",
    )
    assert resolve_oauth_protocol_fields(config, pack_ref="intercom@1.0.1") == (
        ("app.intercom.com", "app.eu.intercom.com", "app.au.intercom.com"),
        "/oauth",
        ("api.intercom.io", "api.eu.intercom.io", "api.au.intercom.io"),
        "/auth/eagle/token",
    )


def test_pack_rules_still_apply_to_intercom():
    """The legitimate pack exemption keeps working, unchanged."""
    config = OAuth2AuthConfig(
        authorize_url=_INTERCOM_AUTHORIZE,
        token_url=_INTERCOM_TOKEN,
        client_id="cid",
        client_secret="sec",
    )
    spec = ApiConnectorOAuthTarget.spec_from_connector_config(config, pack_ref=None)
    url = build_authorize_url(
        spec.authorize_url,
        client_id=spec.client_id,
        redirect_uri=_REDIRECT,
        state="st",
        code_challenge="challenge",
        pkce_exempt_hosts=spec.pkce_exempt_hosts,
        pkce_exempt_path=spec.pkce_exempt_path,
    )
    assert "code_challenge" not in url
    assert "response_type" not in url


def test_strip_drops_only_protocol_keys():
    payload = {
        "authorize_url": _TENANT_IDP_AUTHORIZE,
        "token_url": _TENANT_IDP_TOKEN,
        "client_id": "cid",
        "pkce_exempt_hosts": ["idp.corp.example"],
        "pkce_exempt_path": "/oauth2/authorize",
        "token_minimal_body_hosts": ["idp.corp.example"],
        "token_minimal_body_path": "/oauth2/token",
    }
    assert strip_client_supplied_protocol_fields(payload) == {
        "authorize_url": _TENANT_IDP_AUTHORIZE,
        "token_url": _TENANT_IDP_TOKEN,
        "client_id": "cid",
    }


@pytest.mark.asyncio
async def test_created_connector_does_not_persist_client_supplied_protocol_fields(async_db_session):
    tenant, user, actor = await _seed_tenant_user(async_db_session)
    service = ApiConnectorService(tenant_id=tenant.id, db_session=async_db_session)
    connector = await service.create_connector(
        owner_id=user.id,
        name="tenant-idp",
        description=None,
        base_url="https://idp.corp.example",
        auth_type="oauth2",
        auth_config=strip_client_supplied_protocol_fields(
            {
                "authorize_url": _TENANT_IDP_AUTHORIZE,
                "token_url": _TENANT_IDP_TOKEN,
                "client_id": "cid",
                "client_secret": "sec",
                "pkce_exempt_hosts": ["idp.corp.example"],
                "pkce_exempt_path": "/oauth2/authorize",
                "token_minimal_body_hosts": ["idp.corp.example"],
                "token_minimal_body_path": "/oauth2/token",
            }
        ),
        rate_policy=None,
        schema_source_type="manual",
        schema_source_url=None,
        credential_mode="user",
    )
    stored = connector.auth_config or {}
    # Storage may still echo fields written by an older build; runtime must ignore them anyway.
    assert stored.get("authorize_url") == _TENANT_IDP_AUTHORIZE

    spec = await ApiConnectorOAuthTarget(async_db_session).load_oauth_spec(
        actor=actor,
        resource_id=connector.id,
    )
    assert spec.pkce_exempt_hosts == ()
    url = build_authorize_url(
        spec.authorize_url,
        client_id=spec.client_id,
        redirect_uri=_REDIRECT,
        state="st",
        code_challenge="challenge",
        pkce_exempt_hosts=spec.pkce_exempt_hosts,
        pkce_exempt_path=spec.pkce_exempt_path,
    )
    assert "code_challenge=challenge" in url


async def _seed_tenant_user(async_db_session):
    from apps.shared.common.domain.actor import ActorContext
    from apps.shared.infra.db.models import Tenant, User

    tenant = Tenant(name="tenant_protocol_owner", slug="tenant_protocol_owner", config=None)
    async_db_session.add(tenant)
    await async_db_session.flush()
    user = User(
        username="protocol_owner",
        email=None,
        hashed_password="hashed",
        role="admin",
        tenant_id=tenant.id,
    )
    async_db_session.add(user)
    await async_db_session.flush()
    return tenant, user, ActorContext(tenant_id=tenant.id, user_id=user.id, user_role=user.role)
