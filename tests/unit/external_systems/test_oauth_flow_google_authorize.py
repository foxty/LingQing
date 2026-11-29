"""IntegrationOAuthFlow: Google API connector authorize URL includes offline access."""

from __future__ import annotations

from types import SimpleNamespace
from urllib.parse import parse_qs, urlsplit
from uuid import uuid4

import pytest

from apps.shared.infra.db.models import Tenant, User
from apps.shared.common.domain.actor import ActorContext
from apps.shared.common.domain.types import RESOURCE_TYPE_API_CONNECTOR
from apps.shared.external_systems.api_connector.domain import RatePolicyDomain
from apps.shared.external_systems.api_connector.service import ApiConnectorService
from apps.shared.external_systems.oauth.flow import IntegrationOAuthFlow


@pytest.mark.asyncio
async def test_oauth_start_google_connector_includes_offline_and_consent(async_db_session, monkeypatch):
    monkeypatch.setattr(
        "apps.shared.external_systems.oauth.flow.get_settings",
        lambda: SimpleNamespace(
            TENANT_APP_API_ORIGIN="https://api.example.test",
            PORTAL_ORIGIN="https://portal.example.test",
        ),
    )

    suffix = uuid4().hex[:8]
    tenant = Tenant(name=f"google_oauth_{suffix}", slug=f"google-oauth-{suffix}", config=None)
    async_db_session.add(tenant)
    await async_db_session.flush()
    user = User(
        username=f"google_oauth_user_{suffix}",
        email=None,
        hashed_password="synthetic",
        role="admin",
        tenant_id=tenant.id,
    )
    async_db_session.add(user)
    await async_db_session.flush()
    actor = ActorContext(tenant_id=tenant.id, user_id=user.id, user_role=user.role)

    service = ApiConnectorService(tenant_id=tenant.id, db_session=async_db_session)
    connector = await service.create_connector(
        owner_id=user.id,
        name=f"gmail-oauth-start-{suffix}",
        description=None,
        base_url="https://gmail.googleapis.com/gmail/v1",
        auth_type="oauth2",
        auth_config={
            "auth_method": "oauth2",
            "authorize_url": "https://accounts.google.com/o/oauth2/v2/auth",
            "token_url": "https://oauth2.googleapis.com/token",
            "client_id": "synthetic-google-client",
            "client_secret": "synthetic-google-secret",
            "scopes": ["https://www.googleapis.com/auth/gmail.readonly"],
            "redirect_uri": "https://api.example.test/integrations/oauth/callback",
        },
        rate_policy=RatePolicyDomain(),
        schema_source_type="manual",
        schema_source_url=None,
        credential_mode="user",
    )

    flow = IntegrationOAuthFlow(async_db_session)
    authorize_url = await flow.start(
        actor=actor,
        resource_type=RESOURCE_TYPE_API_CONNECTOR,
        resource_id=connector.id,
    )

    query = parse_qs(urlsplit(authorize_url).query)
    assert query["access_type"] == ["offline"]
    assert query["prompt"] == ["consent"]
    assert "code_challenge=" in authorize_url
    assert "synthetic-google-client" in authorize_url