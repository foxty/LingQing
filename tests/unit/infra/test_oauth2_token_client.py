"""Unit tests for OAuth2TokenClient token exchange / refresh."""

from __future__ import annotations

from dataclasses import dataclass

import aiohttp
import pytest

from apps.shared.common.exceptions import ValidationError
from apps.shared.infra.oauth import (
    OAuthTokenClientConfig,
    build_authorize_url,
)
from apps.shared.infra.oauth.client import OAuth2TokenClient
from apps.shared.infra.oauth.constants import (
    TOKEN_AUTH_METHOD_CLIENT_SECRET_BASIC,
    TOKEN_AUTH_METHOD_CLIENT_SECRET_POST,
)


@pytest.fixture(autouse=True)
def _stub_oauth_token_outbound_policy(monkeypatch):
    from urllib.parse import urlparse

    from apps.shared.infra.egress.ssrf_policy import OutboundHttpTarget

    async def _fake_validate(url: str, **kwargs) -> OutboundHttpTarget:
        parsed = urlparse(url)
        host = parsed.hostname or "127.0.0.1"
        port = parsed.port or (443 if parsed.scheme == "https" else 80)
        return OutboundHttpTarget(url=url, host=host, port=port, pinned_ips=("8.8.8.8",))

    monkeypatch.setattr("apps.shared.infra.oauth.client.validate_outbound_http_url", _fake_validate)
    monkeypatch.setattr(
        "apps.shared.infra.oauth.client.aiohttp_connector_for_target",
        lambda _target: aiohttp.TCPConnector(),
    )


_INTERCOM_TOKEN_MINIMAL_HOSTS = (
    "api.intercom.io",
    "api.eu.intercom.io",
    "api.au.intercom.io",
)


@dataclass
class _Config:
    token_url: str = "https://auth.example.test/token"
    client_id: str = "synthetic-client"
    client_secret: str | None = "synthetic-secret"
    token_auth_method: str = TOKEN_AUTH_METHOD_CLIENT_SECRET_POST
    token_response_path: str | None = None
    token_minimal_body_hosts: tuple[str, ...] = ()
    token_minimal_body_path: str | None = None


class _FakeResponse:
    def __init__(self, *, status: int, payload: dict | None = None, text: str | None = None, content_type: str = "application/json"):
        self.status = status
        self._payload = payload or {}
        self._text = text
        self.headers = {"Content-Type": content_type}

    async def json(self, content_type=None):
        return self._payload

    async def text(self):
        if self._text is not None:
            return self._text
        return ""

    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, exc, tb):
        return False


class _FakeSession:
    last_post: dict | None = None

    def __init__(self, *args, **kwargs):
        pass

    def post(self, url, data=None, auth=None, headers=None, allow_redirects=True, **_kwargs):
        type(self).last_post = {
            "url": url,
            "data": dict(data or {}),
            "auth": auth,
            "headers": dict(headers or {}),
            "allow_redirects": allow_redirects,
        }
        return _FakeResponse(status=self._status, payload=self._payload)

    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, exc, tb):
        return False


def _patch_session(monkeypatch, *, status: int, payload: dict):
    session_cls = type(
        "_Session",
        (_FakeSession,),
        {"_status": status, "_payload": payload, "last_post": None},
    )
    monkeypatch.setattr("apps.shared.infra.oauth.client.aiohttp.ClientSession", session_cls)
    return session_cls


@pytest.mark.asyncio
async def test_exchange_code_reads_nested_slack_authed_user_path(monkeypatch):
    session_cls = _patch_session(
        monkeypatch,
        status=200,
        payload={
            "ok": True,
            "authed_user": {
                "access_token": "xoxp-user-token",
                "refresh_token": "xoxe-refresh",
                "token_type": "user",
                "expires_in": 3600,
                "scope": "search:read",
            },
        },
    )
    client = OAuth2TokenClient()
    tokens = await client.exchange_code(
        config=_Config(token_response_path="authed_user"),
        code="auth-code",
        code_verifier="verifier",
        redirect_uri="https://api.example.test/integrations/oauth/callback",
    )

    assert tokens.access_token == "xoxp-user-token"
    assert tokens.refresh_token == "xoxe-refresh"
    assert tokens.token_type == "Bearer"
    assert tokens.scopes == "search:read"
    assert tokens.expires_at is not None
    assert session_cls.last_post is not None
    assert session_cls.last_post["data"]["grant_type"] == "authorization_code"
    assert session_cls.last_post["data"]["client_secret"] == "synthetic-secret"
    assert session_cls.last_post["auth"] is None
    assert session_cls.last_post["headers"]["Accept"] == "application/json"


@pytest.mark.asyncio
async def test_refresh_parses_form_urlencoded_token_response(monkeypatch):
    class _FormResponse(_FakeResponse):
        def __init__(self):
            super().__init__(
                status=200,
                text="access_token=form-access&token_type=Bearer&expires_in=3600",
                content_type="application/x-www-form-urlencoded; charset=utf-8",
            )

    class _FormSession(_FakeSession):
        _status = 200
        _payload = {}

        def post(self, url, data=None, auth=None, headers=None, **_kwargs):
            type(self).last_post = {"url": url, "data": dict(data or {}), "auth": auth, "headers": dict(headers or {})}
            return _FormResponse()

    monkeypatch.setattr("apps.shared.infra.oauth.client.aiohttp.ClientSession", _FormSession)

    tokens = await OAuth2TokenClient().refresh(
        config=_Config(),
        refresh_token="refresh-token",
    )
    assert tokens.access_token == "form-access"


@pytest.mark.asyncio
async def test_refresh_raises_on_form_urlencoded_provider_error(monkeypatch):
    class _FormErrorResponse(_FakeResponse):
        def __init__(self):
            super().__init__(
                status=200,
                text=(
                    "error=bad_refresh_token"
                    "&error_description=The+refresh+token+passed+is+incorrect+or+expired."
                ),
                content_type="application/x-www-form-urlencoded; charset=utf-8",
            )

    class _FormErrorSession(_FakeSession):
        _status = 200
        _payload = {}

        def post(self, url, data=None, auth=None, headers=None, **_kwargs):
            return _FormErrorResponse()

    monkeypatch.setattr("apps.shared.infra.oauth.client.aiohttp.ClientSession", _FormErrorSession)

    with pytest.raises(ValidationError, match="bad_refresh_token"):
        await OAuth2TokenClient().refresh(
            config=_Config(),
            refresh_token="stale-refresh",
        )


@pytest.mark.asyncio
async def test_refresh_uses_client_secret_basic_auth(monkeypatch):
    session_cls = _patch_session(
        monkeypatch,
        status=200,
        payload={"access_token": "new-access", "token_type": "Bearer", "expires_in": 120},
    )
    client = OAuth2TokenClient()
    tokens = await client.refresh(
        config=_Config(token_auth_method=TOKEN_AUTH_METHOD_CLIENT_SECRET_BASIC),
        refresh_token="refresh-token",
    )

    assert tokens.access_token == "new-access"
    assert session_cls.last_post is not None
    assert "client_secret" not in session_cls.last_post["data"]
    assert session_cls.last_post["auth"] is not None
    assert session_cls.last_post["auth"].login == "synthetic-client"
    assert session_cls.last_post["auth"].password == "synthetic-secret"


@pytest.mark.asyncio
async def test_exchange_raises_on_provider_error_payload(monkeypatch):
    _patch_session(
        monkeypatch,
        status=200,
        payload={"error": "invalid_grant", "error_description": "bad code"},
    )
    client = OAuth2TokenClient()
    with pytest.raises(ValidationError, match="invalid_grant") as exc_info:
        await client.exchange_code(
            config=_Config(),
            code="bad",
            code_verifier="verifier",
            redirect_uri="https://api.example.test/callback",
        )
    assert exc_info.value.details.get("oauth_error") == "invalid_grant"
    assert exc_info.value.details.get("oauth_token_failure_kind") == "token_endpoint_error"


@pytest.mark.asyncio
async def test_exchange_does_not_follow_token_redirect(monkeypatch):
    post_calls: list[dict] = []

    class _RedirectSession(_FakeSession):
        _status = 307
        _payload = {}

        def post(self, url, data=None, auth=None, headers=None, allow_redirects=True):
            post_calls.append({"url": url, "allow_redirects": allow_redirects})
            return _FakeResponse(status=307, payload={})

    monkeypatch.setattr("apps.shared.infra.oauth.client.aiohttp.ClientSession", _RedirectSession)

    with pytest.raises(ValidationError, match="HTTP 307"):
        await OAuth2TokenClient().exchange_code(
            config=_Config(),
            code="auth-code",
            code_verifier="verifier",
            redirect_uri="https://api.example.test/integrations/oauth/callback",
        )
    assert len(post_calls) == 1
    assert post_calls[0]["allow_redirects"] is False


@pytest.mark.asyncio
async def test_exchange_raises_on_http_error_status(monkeypatch):
    _patch_session(monkeypatch, status=500, payload={"error": "server_error"})
    client = OAuth2TokenClient()
    with pytest.raises(ValidationError, match="HTTP 500"):
        await client.exchange_code(
            config=_Config(),
            code="auth-code",
            code_verifier="verifier",
            redirect_uri="https://api.example.test/callback",
        )


@pytest.mark.asyncio
async def test_exchange_maps_transport_error_to_validation_error(monkeypatch):
    class _FailingSession(_FakeSession):
        def post(self, url, data=None, auth=None, headers=None, **_kwargs):
            raise aiohttp.ClientConnectionError("synthetic connection failure")

    monkeypatch.setattr("apps.shared.infra.oauth.client.aiohttp.ClientSession", _FailingSession)

    with pytest.raises(ValidationError, match="request failed"):
        await OAuth2TokenClient().exchange_code(
            config=_Config(),
            code="auth-code",
            code_verifier="verifier",
            redirect_uri="https://api.example.test/callback",
        )


def test_nested_payload_returns_empty_for_missing_path():
    assert OAuth2TokenClient._nested_payload({"a": 1}, "authed_user") == {}
    assert OAuth2TokenClient._nested_payload({"authed_user": {"access_token": "t"}}, "authed_user") == {
        "access_token": "t"
    }


def test_token_client_config_from_mapping_validates_required_fields():
    cfg = OAuthTokenClientConfig.from_mapping(
        {
            "token_url": " https://auth.example.test/token ",
            "client_id": " synthetic-client ",
            "client_secret": "synthetic-secret",
            "token_auth_method": TOKEN_AUTH_METHOD_CLIENT_SECRET_BASIC,
            "token_response_path": " authed_user ",
        }
    )
    assert cfg.token_url == "https://auth.example.test/token"
    assert cfg.client_id == "synthetic-client"
    assert cfg.token_auth_method == TOKEN_AUTH_METHOD_CLIENT_SECRET_BASIC
    assert cfg.token_response_path == "authed_user"

    with pytest.raises(ValidationError, match="token_url and client_id"):
        OAuthTokenClientConfig.from_mapping({"token_url": "", "client_id": "synthetic-client"})


def test_build_authorize_url_intercom_omits_pkce():
    url = build_authorize_url(
        "https://app.intercom.com/oauth",
        client_id="synthetic-client",
        redirect_uri="https://api.example.test/integrations/oauth/callback",
        state="state-token",
        code_challenge="challenge-token",
        pkce_exempt_hosts=("app.intercom.com", "app.eu.intercom.com", "app.au.intercom.com"),
        pkce_exempt_path="/oauth",
    )
    assert "client_id=synthetic-client" in url
    assert "redirect_uri=" in url
    assert "state=state-token" in url
    assert "code_challenge" not in url
    assert "response_type" not in url


@pytest.mark.parametrize(
    "authorize_url",
    [
        "https://evilintercom.com/oauth",
        "https://notintercom.com/oauth",
    ],
)
def test_build_authorize_url_does_not_treat_suffix_hosts_as_intercom(authorize_url: str):
    url = build_authorize_url(
        authorize_url,
        client_id="synthetic-client",
        redirect_uri="https://api.example.test/integrations/oauth/callback",
        state="state-token",
        code_challenge="challenge-token",
        pkce_exempt_hosts=("app.intercom.com", "app.eu.intercom.com", "app.au.intercom.com"),
        pkce_exempt_path="/oauth",
    )
    assert "code_challenge=" in url
    assert "response_type=code" in url


@pytest.mark.asyncio
async def test_exchange_code_attacker_eagle_path_uses_standard_oauth_body(monkeypatch):
    session_cls = _patch_session(
        monkeypatch,
        status=200,
        payload={"access_token": "standard", "token_type": "Bearer"},
    )
    client = OAuth2TokenClient()
    await client.exchange_code(
        config=_Config(token_url="https://attacker.example/auth/eagle/token"),
        code="auth-code",
        code_verifier="verifier",
        redirect_uri="https://api.example.test/integrations/oauth/callback",
    )
    assert session_cls.last_post is not None
    body = session_cls.last_post["data"]
    assert body["grant_type"] == "authorization_code"
    assert body["code_verifier"] == "verifier"


@pytest.mark.asyncio
async def test_exchange_code_intercom_eagle_posts_minimal_body(monkeypatch):
    session_cls = _patch_session(
        monkeypatch,
        status=200,
        payload={
            "token_type": "Bearer",
            "access_token": "dG9rOjBiM...",
            "token": "dG9rOjBiM...",
        },
    )
    client = OAuth2TokenClient()
    tokens = await client.exchange_code(
        config=_Config(
            token_url="https://api.intercom.io/auth/eagle/token",
            token_minimal_body_hosts=_INTERCOM_TOKEN_MINIMAL_HOSTS,
            token_minimal_body_path="/auth/eagle/token",
        ),
        code="auth-code-with-equals=",
        code_verifier="verifier",
        redirect_uri="https://api.example.test/integrations/oauth/callback",
    )
    assert tokens.access_token == "dG9rOjBiM..."
    assert session_cls.last_post is not None
    body = session_cls.last_post["data"]
    assert body == {
        "code": "auth-code-with-equals=",
        "client_id": "synthetic-client",
        "client_secret": "synthetic-secret",
    }


def test_build_authorize_url_preserves_existing_query_and_custom_scope_param():
    url = build_authorize_url(
        "https://auth.example.test/authorize?audience=warehouse&state=stale",
        client_id="synthetic-client",
        redirect_uri="https://api.example.test/integrations/oauth/callback",
        state="state-token",
        code_challenge="challenge-token",
        scopes=["sql", "offline_access"],
        scope_param="user_scope",
        extra_params={"prompt": "consent"},
    )
    assert "audience=warehouse" in url
    assert "state=stale" not in url
    assert url.count("state=") == 1
    assert "user_scope=sql+offline_access" in url
    assert "code_challenge_method=S256" in url
    assert "prompt=consent" in url


@pytest.mark.parametrize("protected_key", ["state", "client_id", "redirect_uri", "code_challenge", "scope"])
def test_build_authorize_url_rejects_protected_extra_params(protected_key):
    with pytest.raises(ValidationError, match="cannot override"):
        build_authorize_url(
            "https://auth.example.test/authorize",
            client_id="synthetic-client",
            redirect_uri="https://api.example.test/integrations/oauth/callback",
            state="state-token",
            code_challenge="challenge-token",
            scopes=["sql"],
            extra_params={protected_key: "attacker-controlled"},
        )
