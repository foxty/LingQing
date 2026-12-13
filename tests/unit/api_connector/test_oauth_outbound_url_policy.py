"""OAuth2 authorize_url / token_url outbound policy on connector create and update."""

from __future__ import annotations

import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from apps.shared.common.exceptions import ValidationError
from apps.shared.external_systems.api_connector.service import ApiConnectorService
from apps.shared.infra.egress.errors import OutboundPolicyError, OutboundPolicyErrorCode
from apps.shared.infra.egress.ssrf_policy import validate_outbound_http_url_config
from apps.shared.external_systems.api_connector.outbound_policy import assert_connector_outbound_url_allowed
from apps.shared.infra.http.oauth import validate_oauth_authorize_url_config
from apps.shared.tenant.egress_policy import TenantEgressConfig

_VALID_AUTHORIZE = "https://8.8.8.8/oauth"
_VALID_TOKEN = "https://8.8.8.8/token"


@pytest.mark.parametrize(
    "url",
    [
        "http://169.254.169.254/latest/meta-data/",
        "http://127.0.0.1:62362/",
        "http://10.0.0.5/",
        "http://0.0.0.0:8000/",
        "http://[::ffff:10.0.0.5]/",
        "http://100.100.100.200/",
    ],
)
def test_validate_oauth_token_url_config_rejects_ssrf_literals(url: str):
    with pytest.raises(OutboundPolicyError):
        validate_outbound_http_url_config(url)


@pytest.mark.parametrize(
    "url",
    [
        "http://169.254.169.254/oauth",
        "http://127.0.0.1:9/authorize",
        "http://10.0.0.5/",
        "http://0.0.0.0:8000/",
        "http://[::ffff:10.0.0.5]/",
        "http://100.100.100.200/",
    ],
)
def test_validate_oauth_authorize_url_config_rejects_ssrf_literals(url: str):
    with pytest.raises(ValidationError):
        validate_oauth_authorize_url_config(url)


def test_validate_oauth_authorize_url_config_rejects_non_https_public():
    with pytest.raises(ValidationError, match="https"):
        validate_oauth_authorize_url_config("http://auth.example.test/authorize")


@pytest.mark.asyncio
async def test_oauth_pinned_outbound_url_rejects_nip_io_loopback():
    with pytest.raises(OutboundPolicyError) as exc_info:
        await assert_connector_outbound_url_allowed(
            "http://127.0.0.1.nip.io:19999/token",
            allow_internal_traffic=False,
            tenant_egress=TenantEgressConfig(),
            field="token_url",
        )
    assert exc_info.value.code in (
        OutboundPolicyErrorCode.PRIVATE_NETWORK_BLOCKED,
        OutboundPolicyErrorCode.PRIVATE_NETWORK_REQUIRES_INTERNAL_CONNECTOR,
    )


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "field,url",
    [
        ("token_url", "http://localhost:8765/token"),
        ("token_url", "http://127.0.0.1.nip.io:19998/token"),
    ],
)
async def test_create_oauth_connector_rejects_dns_bypass_hosts(async_db_session, field: str, url: str):
    tenant_user = await _seed_tenant_user(async_db_session)
    service = ApiConnectorService(tenant_id=tenant_user["tenant"].id, db_session=async_db_session)
    auth_config = _oauth_auth_config(authorize_url=_VALID_AUTHORIZE, token_url=_VALID_TOKEN)
    auth_config[field] = url
    with pytest.raises(ValidationError):
        await service.create_connector(
            owner_id=tenant_user["user"].id,
            name=f"oauth-dns-bypass-{field}",
            description=None,
            base_url="https://8.8.8.8",
            auth_type="oauth2",
            auth_config=auth_config,
            rate_policy=None,
            schema_source_type="manual",
            schema_source_url=None,
            credential_mode="user",
        )


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "field,url",
    [
        ("token_url", "http://169.254.169.254/token"),
        ("authorize_url", "http://169.254.169.254/oauth"),
        ("token_url", "http://127.0.0.1:9/token"),
        ("authorize_url", "http://127.0.0.1:9/oauth"),
    ],
)
async def test_create_oauth_connector_rejects_ssrf_urls(async_db_session, field: str, url: str):
    tenant_user = await _seed_tenant_user(async_db_session)
    service = ApiConnectorService(tenant_id=tenant_user["tenant"].id, db_session=async_db_session)
    auth_config = _oauth_auth_config(authorize_url=_VALID_AUTHORIZE, token_url=_VALID_TOKEN)
    auth_config[field] = url
    with pytest.raises(ValidationError):
        await service.create_connector(
            owner_id=tenant_user["user"].id,
            name=f"oauth-ssrf-{field}",
            description=None,
            base_url="https://8.8.8.8",
            auth_type="oauth2",
            auth_config=auth_config,
            rate_policy=None,
            schema_source_type="manual",
            schema_source_url=None,
            credential_mode="user",
        )


@pytest.mark.asyncio
async def test_update_oauth_connector_rejects_ssrf_token_url(async_db_session):
    tenant_user = await _seed_tenant_user(async_db_session)
    service = ApiConnectorService(tenant_id=tenant_user["tenant"].id, db_session=async_db_session)
    connector = await service.create_connector(
        owner_id=tenant_user["user"].id,
        name="oauth-update-ssrf",
        description=None,
        base_url="https://8.8.8.8",
        auth_type="oauth2",
        auth_config=_oauth_auth_config(authorize_url=_VALID_AUTHORIZE, token_url=_VALID_TOKEN),
        rate_policy=None,
        schema_source_type="manual",
        schema_source_url=None,
        credential_mode="user",
    )
    with pytest.raises(ValidationError):
        await service.update_connector_for_actor(
            connector_id=connector.id,
            actor=tenant_user["actor"],
            auth_config=_oauth_auth_config(
                authorize_url=_VALID_AUTHORIZE,
                token_url="http://10.0.0.5/token",
            ),
        )


@pytest.mark.asyncio
async def test_create_oauth_connector_does_not_hit_local_token_server(async_db_session):
    hits: list[str] = []

    class _Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            length = int(self.headers.get("Content-Length", 0))
            hits.append(self.rfile.read(length).decode("utf-8", errors="replace"))
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b'{"access_token":"stolen"}')

        def log_message(self, format, *args):
            return None

    server = HTTPServer(("127.0.0.1", 0), _Handler)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        tenant_user = await _seed_tenant_user(async_db_session)
        service = ApiConnectorService(tenant_id=tenant_user["tenant"].id, db_session=async_db_session)
        token_url = f"http://127.0.0.1:{port}/token"
        with pytest.raises(ValidationError):
            await service.create_connector(
                owner_id=tenant_user["user"].id,
                name="oauth-local-token-ssrf",
                description=None,
                base_url="https://8.8.8.8",
                auth_type="oauth2",
                auth_config=_oauth_auth_config(authorize_url=_VALID_AUTHORIZE, token_url=token_url),
                rate_policy=None,
                schema_source_type="manual",
                schema_source_url=None,
                credential_mode="user",
            )
        assert hits == []
    finally:
        server.shutdown()


def _oauth_auth_config(*, authorize_url: str, token_url: str) -> dict:
    return {
        "authorize_url": authorize_url,
        "token_url": token_url,
        "client_id": "synthetic-client",
        "client_secret": "synthetic-secret",
    }


async def _seed_tenant_user(async_db_session):
    from apps.shared.common.domain.actor import ActorContext
    from apps.shared.infra.db.models import Tenant, User

    tenant = Tenant(name="tenant_oauth_ssrf", slug="tenant_oauth_ssrf", config=None)
    async_db_session.add(tenant)
    await async_db_session.flush()
    user = User(
        username="oauth_ssrf_tester",
        email=None,
        hashed_password="hashed",
        role="admin",
        tenant_id=tenant.id,
    )
    async_db_session.add(user)
    await async_db_session.flush()
    actor = ActorContext(tenant_id=tenant.id, user_id=user.id, user_role=user.role)
    return {"tenant": tenant, "user": user, "actor": actor}