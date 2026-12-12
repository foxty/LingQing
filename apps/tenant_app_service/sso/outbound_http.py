"""Pinned outbound HTTP for SSO (reuses shared egress resolver + connector)."""

from __future__ import annotations

import json
from typing import Any

import aiohttp

from apps.shared.common.exceptions import ValidationError
from apps.shared.infra.egress.http_client import aiohttp_connector_for_target
from apps.shared.infra.egress.ssrf_policy import OutboundHttpTarget, validate_outbound_http_url
from apps.tenant_app_service.sso.outbound_url import _require_https


def _map_outbound_error(exc: ValidationError, *, field: str) -> ValidationError:
    return ValidationError(
        str(exc),
        {"code": "SSO_OUTBOUND_URL_BLOCKED", "field": field},
    )


async def resolve_sso_outbound_target(url: str, *, field: str) -> OutboundHttpTarget:
    """Resolve and pin outbound target immediately before a request."""
    _require_https(url, field=field)
    try:
        return await validate_outbound_http_url(url)
    except ValidationError as exc:
        raise _map_outbound_error(exc, field=field) from exc


async def sso_http_get_json(
    url: str,
    *,
    field: str,
    timeout: float = 10.0,
    headers: dict[str, str] | None = None,
) -> tuple[int, Any]:
    target = await resolve_sso_outbound_target(url, field=field)
    connector = aiohttp_connector_for_target(target)
    client_timeout = aiohttp.ClientTimeout(total=timeout)
    try:
        async with aiohttp.ClientSession(timeout=client_timeout, connector=connector) as session:
            async with session.get(
                target.url,
                headers=headers or {},
                allow_redirects=False,
            ) as response:
                text = await response.text()
                try:
                    body: Any = json.loads(text) if text else {}
                except json.JSONDecodeError:
                    body = text
                return response.status, body
    finally:
        await connector.close()


async def sso_http_post_form(
    url: str,
    *,
    field: str,
    data: dict[str, str],
    timeout: float = 15.0,
) -> tuple[int, Any]:
    target = await resolve_sso_outbound_target(url, field=field)
    connector = aiohttp_connector_for_target(target)
    client_timeout = aiohttp.ClientTimeout(total=timeout)
    form_headers = {"Content-Type": "application/x-www-form-urlencoded"}
    try:
        async with aiohttp.ClientSession(timeout=client_timeout, connector=connector) as session:
            async with session.post(
                target.url,
                data=data,
                headers=form_headers,
                allow_redirects=False,
            ) as response:
                text = await response.text()
                try:
                    body: Any = json.loads(text) if text else {}
                except json.JSONDecodeError:
                    body = text
                return response.status, body
    finally:
        await connector.close()
