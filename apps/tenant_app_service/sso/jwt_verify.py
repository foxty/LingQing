"""OIDC id_token signature verification via JWKS."""

from __future__ import annotations

import httpx
from jose import JWTError, jwk, jwt

from apps.shared.common.exceptions import AuthenticationError
from apps.tenant_app_service.sso.outbound_url import allowed_oidc_jwt_algorithms, validate_sso_outbound_url


def _invalid_signature(message: str = "id_token signature invalid") -> AuthenticationError:
    return AuthenticationError(message, {"code": "SSO_INVALID_SIGNATURE"})


def _reject_disallowed_alg(alg: str | None) -> None:
    if not alg or alg.lower() == "none" or alg.upper().startswith("HS"):
        raise _invalid_signature("id_token uses a disallowed signing algorithm")
    if alg not in allowed_oidc_jwt_algorithms():
        raise _invalid_signature("id_token uses an unsupported signing algorithm")


async def fetch_jwks(*, jwks_uri: str, http_client: httpx.AsyncClient) -> dict:
    await validate_sso_outbound_url(jwks_uri, field="jwks_uri")
    resp = await http_client.get(jwks_uri, timeout=10.0)
    if resp.status_code != 200:
        raise AuthenticationError(
            f"JWKS fetch failed: {resp.status_code}",
            {"code": "SSO_JWKS_FETCH_FAILED"},
        )
    body = resp.json()
    keys = body.get("keys")
    if not isinstance(keys, list) or not keys:
        raise AuthenticationError("JWKS response missing keys", {"code": "SSO_JWKS_FETCH_FAILED"})
    return body


def _resolve_jwk(jwks: dict, kid: str | None) -> dict:
    keys = jwks.get("keys") or []
    if kid:
        for item in keys:
            if item.get("kid") == kid:
                return item
        raise _invalid_signature("id_token signing key not found in JWKS")
    if len(keys) == 1:
        return keys[0]
    raise _invalid_signature("id_token missing kid and JWKS is ambiguous")


async def verify_id_token(
    *,
    id_token: str,
    jwks_uri: str,
    issuer: str,
    client_id: str,
    http_client: httpx.AsyncClient,
) -> dict:
    """Verify JWT signature and standard OIDC claims; returns decoded payload."""
    try:
        header = jwt.get_unverified_header(id_token)
    except JWTError as exc:
        raise AuthenticationError("Malformed id_token", {"code": "SSO_MALFORMED_ID_TOKEN"}) from exc

    alg = header.get("alg")
    _reject_disallowed_alg(alg if isinstance(alg, str) else None)

    jwks = await fetch_jwks(jwks_uri=jwks_uri, http_client=http_client)
    jwk_dict = _resolve_jwk(jwks, header.get("kid") if isinstance(header.get("kid"), str) else None)
    try:
        key = jwk.construct(jwk_dict)
    except Exception as exc:
        raise _invalid_signature("id_token signing key is unusable") from exc

    try:
        return jwt.decode(
            id_token,
            key,
            algorithms=[alg],
            audience=client_id,
            issuer=issuer,
            options={"verify_at_hash": False},
        )
    except JWTError as exc:
        raise _invalid_signature() from exc