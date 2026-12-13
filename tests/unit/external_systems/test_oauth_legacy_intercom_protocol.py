"""Legacy Intercom OAuth rows without stored protocol fields keep main-branch behavior."""

from __future__ import annotations

import pytest

from apps.shared.external_systems.api_connector.domain import OAuth2AuthConfig
from apps.shared.external_systems.api_connector.service import ApiConnectorService
from apps.shared.external_systems.oauth.flow import ApiConnectorOAuthTarget
from apps.shared.external_systems.packs.loader import ApiConnectorPackCatalog
from apps.shared.external_systems.packs.versioning import pack_update_metadata
from apps.shared.infra.oauth import OAuth2TokenClient, build_authorize_url

_INTERCOM_AUTHORIZE = "https://app.intercom.com/oauth"
_INTERCOM_TOKEN = "https://api.intercom.io/auth/eagle/token"
_REDIRECT = "https://api.example.test/integrations/oauth/callback"


def _legacy_intercom_auth_config() -> OAuth2AuthConfig:
    return OAuth2AuthConfig(
        authorize_url=_INTERCOM_AUTHORIZE,
        token_url=_INTERCOM_TOKEN,
        client_id="cid",
        client_secret="sec",
        scopes=[],
    )


def test_legacy_auth_config_authorize_url_matches_main_branch():
    config = _legacy_intercom_auth_config()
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
    assert "client_id=cid" in url
    assert "state=st" in url
    assert "response_type" not in url
    assert "code_challenge" not in url
    assert url.startswith("https://app.intercom.com/oauth?")


@pytest.mark.asyncio
async def test_legacy_auth_config_token_exchange_body_matches_main_branch(monkeypatch):
    from tests.unit.infra.test_oauth2_token_client import _patch_session

    session_cls = _patch_session(
        monkeypatch,
        status=200,
        payload={"access_token": "tok", "token_type": "Bearer"},
    )
    config = _legacy_intercom_auth_config()
    spec = ApiConnectorOAuthTarget.spec_from_connector_config(config, pack_ref=None)
    client = OAuth2TokenClient()
    await client.exchange_code(
        config=spec,
        code="c",
        code_verifier="v",
        redirect_uri=_REDIRECT,
    )
    assert session_cls.last_post is not None
    assert session_cls.last_post["data"] == {
        "code": "c",
        "client_id": "cid",
        "client_secret": "sec",
    }


def test_evilintercom_authorize_url_does_not_inherit_intercom_pkce_exempt():
    config = OAuth2AuthConfig(
        authorize_url="https://evilintercom.com/oauth",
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
    assert "code_challenge=" in url
    assert "response_type=code" in url


def test_legacy_pack_installed_connector_uses_manifest_without_stored_fields():
    config = _legacy_intercom_auth_config()
    spec = ApiConnectorOAuthTarget.spec_from_connector_config(config, pack_ref="intercom@1")
    assert "app.intercom.com" in spec.pkce_exempt_hosts
    assert spec.pkce_exempt_path == "/oauth"
    assert "api.intercom.io" in spec.token_minimal_body_hosts
    assert spec.token_minimal_body_path == "/auth/eagle/token"


@pytest.mark.asyncio
async def test_manual_intercom_connector_start_oauth_omits_pkce(async_db_session):
    tenant_user = await _seed_tenant_user(async_db_session)
    service = ApiConnectorService(tenant_id=tenant_user["tenant"].id, db_session=async_db_session)
    connector = await service.create_connector(
        owner_id=tenant_user["user"].id,
        name="intercom-manual",
        description=None,
        base_url="https://api.intercom.io",
        auth_type="oauth2",
        auth_config={
            "authorize_url": _INTERCOM_AUTHORIZE,
            "token_url": _INTERCOM_TOKEN,
            "client_id": "cid",
            "client_secret": "sec",
        },
        rate_policy=None,
        schema_source_type="manual",
        schema_source_url=None,
        credential_mode="user",
    )
    assert connector.pack_ref is None
    target = ApiConnectorOAuthTarget(async_db_session)
    spec = await target.load_oauth_spec(actor=tenant_user["actor"], resource_id=connector.id)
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


def test_intercom_pack_update_available_when_installed_behind_catalog():
    catalog_version, update_available = pack_update_metadata(
        pack_ref="intercom@1",
        installed_pack_version="1.0.0",
    )
    assert catalog_version == "1.0.1"
    assert update_available is True


@pytest.mark.asyncio
async def test_sync_pack_oauth_backfills_protocol_fields_for_legacy_row(async_db_session):
    tenant_user = await _seed_tenant_user(async_db_session)
    service = ApiConnectorService(tenant_id=tenant_user["tenant"].id, db_session=async_db_session)
    connector = await service.create_connector(
        owner_id=tenant_user["user"].id,
        name="intercom-pack-legacy",
        description=None,
        base_url="https://api.intercom.io",
        auth_type="oauth2",
        auth_config={
            "authorize_url": _INTERCOM_AUTHORIZE,
            "token_url": _INTERCOM_TOKEN,
            "client_id": "cid",
            "client_secret": "sec",
        },
        rate_policy=None,
        schema_source_type="manual",
        schema_source_url=None,
        credential_mode="user",
        pack_ref="intercom@1",
        installed_pack_version="1.0.0",
    )
    manifest = ApiConnectorPackCatalog().get("intercom")
    changed = await service.sync_pack_oauth_from_manifest(connector.id, manifest.oauth)
    assert changed[2] is True
    refreshed = await service.get_connector_for_actor(connector_id=connector.id, actor=tenant_user["actor"])
    assert refreshed.auth_config["pkce_exempt_hosts"]
    assert refreshed.auth_config["token_minimal_body_path"] == "/auth/eagle/token"


async def _seed_tenant_user(async_db_session):
    from apps.shared.common.domain.actor import ActorContext
    from apps.shared.infra.db.models import Tenant, User

    tenant = Tenant(name="tenant_intercom_legacy", slug="tenant_intercom_legacy", config=None)
    async_db_session.add(tenant)
    await async_db_session.flush()
    user = User(
        username="intercom_legacy_tester",
        email=None,
        hashed_password="hashed",
        role="admin",
        tenant_id=tenant.id,
    )
    async_db_session.add(user)
    await async_db_session.flush()
    actor = ActorContext(tenant_id=tenant.id, user_id=user.id, user_role=user.role)
    return {"tenant": tenant, "user": user, "actor": actor}