"""Unified HTTP egress transport (data plane)."""

from __future__ import annotations

from typing import Any
from urllib.parse import urlparse

import aiohttp

from apps.shared.infra.egress.errors import OutboundPolicyError, OutboundPolicyErrorCode
from apps.shared.infra.egress.http_client import aiohttp_connector_for_target
from apps.shared.infra.egress.profile import IpPolicyTier, OutboundHttpProfile
from apps.shared.infra.egress.ssrf_policy import pinned_ips_require_tenant_allowlist, validate_outbound_http_url
from apps.shared.infra.logging import get_logger

logger = get_logger(__name__)


async def outbound_http_request(
    *,
    profile: OutboundHttpProfile,
    method: str,
    url: str,
    headers: dict[str, str],
    query: dict[str, Any],
    body: Any,
    timeout_ms: int,
) -> tuple[int, dict[str, str], Any]:
    if profile.use_proxy:
        raise OutboundPolicyError(
            OutboundPolicyErrorCode.PROXY_NOT_ENABLED, "HTTP egress proxy routing is not enabled yet"
        )

    parsed_host = urlparse(url).hostname
    if profile.ip_policy_tier == IpPolicyTier.INTERNAL and profile.internal_gate is None:
        raise OutboundPolicyError(OutboundPolicyErrorCode.INTERNAL_GATE_REQUIRED)

    target = await validate_outbound_http_url(url, ip_policy_tier=profile.ip_policy_tier)
    if profile.ip_policy_tier == IpPolicyTier.INTERNAL:
        assert profile.internal_gate is not None
        if pinned_ips_require_tenant_allowlist(
            target.pinned_ips,
            ip_policy_tier=profile.ip_policy_tier,
        ):
            profile.internal_gate.assert_permitted(parsed_host, field="URL host")
    request_url = target.url
    tcp_connector = aiohttp_connector_for_target(target)

    timeout = aiohttp.ClientTimeout(total=max(timeout_ms, 1) / 1000)
    content_type = next((value for key, value in headers.items() if key.lower() == "content-type"), "")
    request_kwargs = {"data": body} if content_type.startswith("application/x-www-form-urlencoded") else {"json": body}
    logger.info(
        "Outbound %s %s tier=%s",
        method,
        url,
        profile.ip_policy_tier,
    )

    try:
        async with aiohttp.ClientSession(timeout=timeout, connector=tcp_connector) as session:
            async with session.request(
                method=method,
                url=request_url,
                headers=headers,
                params=query,
                allow_redirects=False,
                **request_kwargs,
            ) as response:
                return await _read_response(response)
    finally:
        await tcp_connector.close()


async def _read_response(response: aiohttp.ClientResponse) -> tuple[int, dict[str, str], Any]:
    text = await response.text()
    try:
        payload: Any = await response.json(content_type=None)
    except Exception:
        payload = text
    return response.status, dict(response.headers), payload
