"""OAuth 2.0 token endpoint adapter."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any
from urllib.parse import parse_qs

import aiohttp

from apps.shared.common.exceptions import ValidationError
from apps.shared.infra.egress.http_client import aiohttp_connector_for_target
from apps.shared.infra.egress.profile import IpPolicyTier
from apps.shared.infra.egress.ssrf_policy import validate_outbound_http_url
from apps.shared.infra.oauth.constants import TOKEN_AUTH_METHOD_CLIENT_SECRET_BASIC
from apps.shared.infra.oauth.models import OAuthTokenEndpointConfig, OAuthTokenSet
from apps.shared.infra.oauth.url_policy import http_url_matches_allowed_host_and_path

# monday.com oauth_ms token responses ship a single CSP header ~11.3 KiB (measured 2025-12); aiohttp default is 8190.
_OAUTH_TOKEN_HTTP_MAX_HEADER_BYTES = 16_384


def _uses_minimal_token_exchange_body(config: OAuthTokenEndpointConfig) -> bool:
    hosts = getattr(config, "token_minimal_body_hosts", None) or ()
    path = getattr(config, "token_minimal_body_path", None)
    if not hosts or not path:
        return False
    return http_url_matches_allowed_host_and_path(
        config.token_url,
        allowed_hosts=hosts,
        allowed_path=path,
    )


def _clip_oauth_error_text(value: str, *, max_len: int = 240) -> str:
    cleaned = " ".join(value.split())
    return cleaned[:max_len]


def _oauth_error_code(payload: dict[str, Any]) -> str | None:
    error = payload.get("error")
    if isinstance(error, str) and error.strip():
        return error.strip()
    return None


def _oauth_token_validation_error(
    *,
    message: str,
    failure_kind: str,
    http_status: int | None = None,
    oauth_error: str | None = None,
) -> ValidationError:
    details: dict[str, Any] = {"oauth_token_failure_kind": failure_kind}
    if http_status is not None:
        details["http_status"] = http_status
    if oauth_error:
        details["oauth_error"] = oauth_error
    return ValidationError(message, details)


def _oauth_token_payload_hint(payload: dict[str, Any]) -> str:
    """Safe IdP error fields for logs and portal hints (no tokens)."""
    error = payload.get("error")
    if not isinstance(error, str) or not error.strip():
        return ""
    parts = [error.strip()]
    description = payload.get("error_description")
    if isinstance(description, str) and description.strip():
        parts.append(_clip_oauth_error_text(description))
    return f" ({'; '.join(parts)})"


class OAuth2TokenClient:
    async def exchange_code(
        self,
        *,
        config: OAuthTokenEndpointConfig,
        code: str,
        code_verifier: str,
        redirect_uri: str,
    ) -> OAuthTokenSet:
        if _uses_minimal_token_exchange_body(config):
            data = {"code": code}
        else:
            data = {
                "grant_type": "authorization_code",
                "code": code,
                "code_verifier": code_verifier,
                "redirect_uri": redirect_uri,
            }
        return await self._request_token(config=config, data=data)

    async def refresh(
        self,
        *,
        config: OAuthTokenEndpointConfig,
        refresh_token: str,
    ) -> OAuthTokenSet:
        return await self._request_token(
            config=config,
            data={
                "grant_type": "refresh_token",
                "refresh_token": refresh_token,
            },
        )

    async def _request_token(
        self,
        *,
        config: OAuthTokenEndpointConfig,
        data: dict[str, str],
    ) -> OAuthTokenSet:
        request_data = {**data, "client_id": config.client_id}
        auth = None
        if config.client_secret:
            if config.token_auth_method == TOKEN_AUTH_METHOD_CLIENT_SECRET_BASIC:
                auth = aiohttp.BasicAuth(config.client_id, config.client_secret)
            else:
                request_data["client_secret"] = config.client_secret

        timeout = aiohttp.ClientTimeout(total=30)
        connector: aiohttp.TCPConnector | None = None
        try:
            target = await validate_outbound_http_url(config.token_url, ip_policy_tier=IpPolicyTier.PUBLIC)
            connector = aiohttp_connector_for_target(target)
            async with aiohttp.ClientSession(
                connector=connector,
                timeout=timeout,
                max_line_size=_OAUTH_TOKEN_HTTP_MAX_HEADER_BYTES,
                max_field_size=_OAUTH_TOKEN_HTTP_MAX_HEADER_BYTES,
            ) as session:
                async with session.post(
                    target.url,
                    data=request_data,
                    auth=auth,
                    headers={"Accept": "application/json"},
                    allow_redirects=False,
                ) as response:
                    payload = await self._response_payload(response)
                    if response.status < 200 or response.status >= 300:
                        hint = _oauth_token_payload_hint(payload)
                        raise _oauth_token_validation_error(
                            message=f"OAuth token endpoint returned HTTP {response.status}{hint}",
                            failure_kind="token_endpoint_error",
                            http_status=response.status,
                            oauth_error=_oauth_error_code(payload),
                        )
        except aiohttp.ClientResponseError as exc:
            status = exc.status
            message = _clip_oauth_error_text(exc.message or str(exc))
            raise _oauth_token_validation_error(
                message=f"OAuth token endpoint returned HTTP {status} ({message})",
                failure_kind="token_endpoint_error",
                http_status=status,
            ) from exc
        except (aiohttp.ClientError, TimeoutError) as exc:
            cause = _clip_oauth_error_text(str(exc) or type(exc).__name__)
            raise _oauth_token_validation_error(
                message=f"OAuth token endpoint request failed ({cause})",
                failure_kind="transport",
            ) from exc
        finally:
            if connector is not None:
                await connector.close()

        token_payload = self._nested_payload(payload, config.token_response_path)
        error = token_payload.get("error") or payload.get("error")
        if error:
            merged = {**payload, **token_payload}
            hint = _oauth_token_payload_hint(merged)
            oauth_error = _oauth_error_code(merged) or str(error)
            if hint:
                raise _oauth_token_validation_error(
                    message=f"OAuth token exchange failed{hint}",
                    failure_kind="token_endpoint_error",
                    oauth_error=oauth_error,
                )
            raise _oauth_token_validation_error(
                message=f"OAuth token exchange failed: {error}",
                failure_kind="token_endpoint_error",
                oauth_error=oauth_error,
            )
        access_token = token_payload.get("access_token")
        if not isinstance(access_token, str) or not access_token:
            raise ValidationError("OAuth token response did not include access_token")

        expires_at = None
        expires_in = token_payload.get("expires_in")
        if expires_in is not None:
            try:
                expires_at = datetime.now(UTC) + timedelta(seconds=max(int(expires_in), 0))
            except (TypeError, ValueError):
                expires_at = None

        # Providers like Slack report token_type "user"; HTTP Authorization uses Bearer.
        raw_token_type = token_payload.get("token_type")
        token_type = "Bearer"
        if isinstance(raw_token_type, str) and raw_token_type.strip().lower() == "bearer":
            token_type = "Bearer"

        return OAuthTokenSet(
            access_token=access_token,
            refresh_token=token_payload.get("refresh_token"),
            token_type=token_type,
            expires_at=expires_at,
            scopes=token_payload.get("scope"),
        )

    @staticmethod
    async def _response_payload(response: aiohttp.ClientResponse) -> dict[str, Any]:
        content_type = (response.headers.get("Content-Type") or "").lower()
        if "application/x-www-form-urlencoded" in content_type:
            text = await response.text()
            parsed = parse_qs(text, keep_blank_values=True)
            return {key: values[0] if len(values) == 1 else values for key, values in parsed.items()}

        try:
            payload = await response.json(content_type=None)
        except Exception as exc:
            text = await response.text()
            if "=" in text and "&" in text:
                parsed = parse_qs(text, keep_blank_values=True)
                return {key: values[0] if len(values) == 1 else values for key, values in parsed.items()}
            raise ValidationError("OAuth token endpoint returned a non-JSON response") from exc
        if not isinstance(payload, dict):
            raise ValidationError("OAuth token endpoint returned an invalid response")
        return payload

    @staticmethod
    def _nested_payload(payload: dict[str, Any], path: str | None) -> dict[str, Any]:
        current: Any = payload
        if path:
            for part in path.split("."):
                if not isinstance(current, dict):
                    break
                current = current.get(part)
        return current if isinstance(current, dict) else {}
