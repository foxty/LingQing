"""Unit tests for the generic OIDC adapter security invariants.

Locks PKCE S256, nonce, issuer/audience/expiry checks, JWKS signature verification,
and protected authorize-URL params. JWKS HTTP is mocked; DNS outbound checks are patched off.
"""

import base64
import hashlib
import json
import time

import pytest
from jose import jwt

from apps.shared.common.exceptions import AuthenticationError, ValidationError
from apps.shared.infra.oauth import generate_nonce, generate_pkce
from apps.tenant_app_service.sso.domain import ProviderConfig
from apps.tenant_app_service.sso.providers import OidcAdapter, fetch_discovery, get_adapter
from tests.unit.sso.jwt_test_keys import generate_rsa_signing_material, sign_id_token

_KID = "test-kid"
_JWKS_URI = "https://idp.example/jwks"


@pytest.fixture(scope="module")
def signing_keys():
    return generate_rsa_signing_material(kid=_KID)


@pytest.fixture(autouse=True)
def _patch_sso_http(monkeypatch, signing_keys):
    _, _, jwk_dict = signing_keys

    async def _sso_get(url: str, *, field: str, timeout: float = 10.0, headers=None):
        if url == _JWKS_URI and field == "jwks_uri":
            return 200, {"keys": [jwk_dict]}
        raise AssertionError(f"unexpected SSO GET {url} ({field})")

    monkeypatch.setattr("apps.tenant_app_service.sso.outbound_http.sso_http_get_json", _sso_get)
    monkeypatch.setattr("apps.tenant_app_service.sso.jwt_verify.sso_http_get_json", _sso_get)


def _adapter() -> OidcAdapter:
    return OidcAdapter()


def _config(**overrides) -> ProviderConfig:
    base = dict(
        client_id="cid",
        client_secret="sec",
        issuer="https://idp.example",
        scopes=["openid", "email", "profile"],
        authorize_endpoint="https://idp.example/authorize",
        token_endpoint="https://idp.example/token",
        userinfo_endpoint=None,
        jwks_uri=_JWKS_URI,
        extra_authorize_params={},
    )
    base.update(overrides)
    return ProviderConfig(**base)


def _payload(**overrides) -> dict:
    base = dict(
        iss="https://idp.example",
        aud="cid",
        sub="sub-1",
        email="alice@company.com",
        nonce="NONCE",
        exp=int(time.time()) + 600,
        name="Alice",
    )
    base.update(overrides)
    return base


def _signed_token(pem: bytes, payload: dict, **sign_kw) -> str:
    return sign_id_token(pem=pem, payload=payload, kid=_KID, **sign_kw)


# ---------- PKCE ----------


def test_pkce_returns_three_distinct_random_values():
    state, verifier, challenge = generate_pkce()
    assert state and verifier and challenge
    assert state != verifier != challenge


def test_pkce_challenge_is_s256_of_verifier():
    _, verifier, challenge = generate_pkce()
    digest = hashlib.sha256(verifier.encode("ascii")).digest()
    expected = base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")
    assert challenge == expected


def test_pkce_state_is_high_entropy():
    a = generate_pkce()
    b = generate_pkce()
    assert a[0] != b[0]


def test_generate_nonce_is_random():
    assert generate_nonce() != generate_nonce()


# ---------- Authorize URL ----------


def test_authorize_url_contains_required_params():
    cfg = _config()
    url = OidcAdapter().build_authorize_url(
        config=cfg,
        redirect_uri="https://app/callback",
        state="STATE",
        nonce="NONCE",
        code_challenge="CHALLENGE",
    )
    assert url.startswith("https://idp.example/authorize?")
    assert "response_type=code" in url
    assert "client_id=cid" in url
    assert "redirect_uri=https" in url
    assert "state=STATE" in url
    assert "nonce=NONCE" in url
    assert "code_challenge=CHALLENGE" in url
    assert "code_challenge_method=S256" in url
    assert "scope=openid+email+profile" in url


def test_authorize_url_rejects_protected_param_overrides():
    cfg = _config(
        extra_authorize_params={
            "client_id": "evil",
            "state": "evil",
            "code_challenge": "evil",
            "redirect_uri": "https://evil",
            "scope": "evil",
            "prompt": "login",
        }
    )
    url = OidcAdapter().build_authorize_url(
        config=cfg,
        redirect_uri="https://app/callback",
        state="STATE",
        nonce="NONCE",
        code_challenge="CHALLENGE",
    )
    assert "client_id=cid" in url
    assert "state=STATE" in url
    assert "code_challenge=CHALLENGE" in url
    assert "redirect_uri=https%3A%2F%2Fapp%2Fcallback" in url
    assert "scope=openid" in url
    assert "prompt=login" in url


def test_authorize_url_requires_discovery_first():
    cfg = _config(authorize_endpoint=None)
    with pytest.raises(ValidationError):
        OidcAdapter().build_authorize_url(
            config=cfg,
            redirect_uri="https://app/callback",
            state="S",
            nonce="N",
            code_challenge="C",
        )


# ---------- id_token validation ----------


@pytest.mark.asyncio
async def test_extract_identity_success(signing_keys):
    _, pem, jwk_dict = signing_keys
    cfg = _config()
    token = {"id_token": _signed_token(pem, _payload())}
    ident = await _adapter().extract_identity(config=cfg, token_response=token, expected_nonce="NONCE")
    assert ident.external_subject == "sub-1"
    assert ident.email == "alice@company.com"
    assert ident.display_name == "Alice"


@pytest.mark.asyncio
async def test_extract_identity_rejects_issuer_mismatch(signing_keys):
    _, pem, jwk_dict = signing_keys
    cfg = _config()
    token = {"id_token": _signed_token(pem, _payload(iss="https://evil"))}
    with pytest.raises(AuthenticationError) as exc:
        await _adapter().extract_identity(config=cfg, token_response=token, expected_nonce="NONCE")
    assert exc.value.details.get("code") == "SSO_INVALID_SIGNATURE"


@pytest.mark.asyncio
async def test_extract_identity_rejects_audience_mismatch(signing_keys):
    _, pem, jwk_dict = signing_keys
    cfg = _config()
    token = {"id_token": _signed_token(pem, _payload(aud="other-client"))}
    with pytest.raises(AuthenticationError) as exc:
        await _adapter().extract_identity(config=cfg, token_response=token, expected_nonce="NONCE")
    assert exc.value.details.get("code") == "SSO_INVALID_SIGNATURE"


@pytest.mark.asyncio
async def test_extract_identity_accepts_audience_list(signing_keys):
    _, pem, jwk_dict = signing_keys
    cfg = _config()
    token = {"id_token": _signed_token(pem, _payload(aud=["other", "cid"]))}
    ident = await _adapter().extract_identity(config=cfg, token_response=token, expected_nonce="NONCE")
    assert ident.external_subject == "sub-1"


@pytest.mark.asyncio
async def test_extract_identity_rejects_nonce_mismatch(signing_keys):
    _, pem, jwk_dict = signing_keys
    cfg = _config()
    token = {"id_token": _signed_token(pem, _payload(nonce="WRONG"))}
    with pytest.raises(AuthenticationError) as exc:
        await _adapter().extract_identity(config=cfg, token_response=token, expected_nonce="NONCE")
    assert exc.value.details.get("code") == "SSO_NONCE_MISMATCH"


@pytest.mark.asyncio
async def test_extract_identity_rejects_expired_token(signing_keys):
    _, pem, jwk_dict = signing_keys
    cfg = _config()
    token = {"id_token": _signed_token(pem, _payload(exp=int(time.time()) - 1))}
    with pytest.raises(AuthenticationError) as exc:
        await _adapter().extract_identity(config=cfg, token_response=token, expected_nonce="NONCE")
    assert exc.value.details.get("code") == "SSO_INVALID_SIGNATURE"


@pytest.mark.asyncio
async def test_extract_identity_rejects_missing_sub(signing_keys):
    _, pem, jwk_dict = signing_keys
    cfg = _config()
    token = {"id_token": _signed_token(pem, _payload(sub=None))}
    with pytest.raises(AuthenticationError):
        await _adapter().extract_identity(config=cfg, token_response=token, expected_nonce="NONCE")


@pytest.mark.asyncio
async def test_extract_identity_rejects_missing_id_token():
    cfg = _config()
    with pytest.raises(AuthenticationError):
        await OidcAdapter().extract_identity(config=cfg, token_response={}, expected_nonce="NONCE")


@pytest.mark.asyncio
async def test_extract_identity_rejects_malformed_id_token(signing_keys):
    _, _, jwk_dict = signing_keys
    cfg = _config()
    with pytest.raises(AuthenticationError):
        await _adapter().extract_identity(
            config=cfg, token_response={"id_token": "not.a.jwt"}, expected_nonce="NONCE"
        )


@pytest.mark.asyncio
async def test_extract_identity_rejects_tampered_payload(signing_keys):
    _, pem, jwk_dict = signing_keys
    cfg = _config()
    good = _signed_token(pem, _payload())
    header, _body, sig = good.split(".")
    tampered_body = base64.urlsafe_b64encode(
        json.dumps(_payload(sub="attacker")).encode()
    ).rstrip(b"=").decode("ascii")
    token = {"id_token": f"{header}.{tampered_body}.{sig}"}
    with pytest.raises(AuthenticationError) as exc:
        await _adapter().extract_identity(config=cfg, token_response=token, expected_nonce="NONCE")
    assert exc.value.details.get("code") == "SSO_INVALID_SIGNATURE"


def _b64url_dict(data: dict) -> str:
    return base64.urlsafe_b64encode(json.dumps(data).encode()).rstrip(b"=").decode("ascii")


@pytest.mark.asyncio
async def test_extract_identity_rejects_alg_none(signing_keys):
    _, _, jwk_dict = signing_keys
    cfg = _config()
    token_str = f"{_b64url_dict({'alg': 'none', 'typ': 'JWT'})}.{_b64url_dict(_payload())}."
    with pytest.raises(AuthenticationError) as exc:
        await _adapter().extract_identity(
            config=cfg, token_response={"id_token": token_str}, expected_nonce="NONCE"
        )
    assert exc.value.details.get("code") == "SSO_INVALID_SIGNATURE"


@pytest.mark.asyncio
async def test_extract_identity_rejects_hs256(signing_keys):
    _, _, jwk_dict = signing_keys
    cfg = _config()
    token_str = jwt.encode(_payload(), cfg.client_secret, algorithm="HS256", headers={"kid": _KID})
    with pytest.raises(AuthenticationError) as exc:
        await _adapter().extract_identity(
            config=cfg, token_response={"id_token": token_str}, expected_nonce="NONCE"
        )
    assert exc.value.details.get("code") == "SSO_INVALID_SIGNATURE"


@pytest.mark.asyncio
async def test_extract_identity_rejects_unknown_kid(signing_keys):
    _, pem, jwk_dict = signing_keys
    cfg = _config()
    token_str = sign_id_token(pem=pem, payload=_payload(), kid="missing-kid")
    with pytest.raises(AuthenticationError) as exc:
        await _adapter().extract_identity(
            config=cfg, token_response={"id_token": token_str}, expected_nonce="NONCE"
        )
    assert exc.value.details.get("code") == "SSO_INVALID_SIGNATURE"


@pytest.mark.asyncio
async def test_extract_identity_lowercases_email(signing_keys):
    _, pem, jwk_dict = signing_keys
    cfg = _config()
    token = {"id_token": _signed_token(pem, _payload(email="Alice@Company.COM"))}
    ident = await _adapter().extract_identity(config=cfg, token_response=token, expected_nonce="NONCE")
    assert ident.email == "alice@company.com"


# ---------- Adapter lookup ----------


def test_get_adapter_returns_oidc():
    adapter = get_adapter("oidc")
    assert adapter.provider_type == "oidc"


def test_get_adapter_rejects_unknown_type():
    with pytest.raises(ValidationError):
        get_adapter("saml")


@pytest.mark.asyncio
async def test_fetch_discovery_rejects_remote_issuer_mismatch(monkeypatch):
    async def _discovery_doc(url: str, *, field: str, timeout: float = 10.0, headers=None):
        return 200, {
            "issuer": "https://evil.example",
            "authorization_endpoint": "https://evil.example/authorize",
            "token_endpoint": "https://evil.example/token",
            "jwks_uri": "https://evil.example/jwks",
        }

    monkeypatch.setattr("apps.tenant_app_service.sso.providers.sso_http_get_json", _discovery_doc)
    cfg = _config(
        authorize_endpoint=None,
        token_endpoint=None,
        userinfo_endpoint=None,
        jwks_uri=None,
    )
    with pytest.raises(AuthenticationError) as exc:
        await fetch_discovery(cfg)
    assert exc.value.details.get("code") == "SSO_ISSUER_MISMATCH"