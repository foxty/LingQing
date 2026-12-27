"""Unified HTTP egress transport (data plane)."""

from __future__ import annotations

from typing import Any, Literal
from urllib.parse import urljoin, urlparse

import aiohttp

from apps.shared.common.http_utils import (
    DEFAULT_MAX_HTTP_REDIRECTS,
    content_type_implies_binary,
    is_form_urlencoded_content_type,
    is_redirect_http_status,
)
from apps.shared.infra.egress.errors import OutboundPolicyError, OutboundPolicyErrorCode
from apps.shared.infra.egress.http_client import aiohttp_connector_for_target
from apps.shared.infra.egress.profile import IpPolicyTier, OutboundHttpProfile
from apps.shared.infra.egress.ssrf_policy import pinned_ips_require_tenant_allowlist, validate_outbound_http_url
from apps.shared.infra.logging import get_logger

logger = get_logger(__name__)

BinaryReadMode = Literal["never", "force", "auto"]


async def outbound_http_request(
    *,
    profile: OutboundHttpProfile,
    method: str,
    url: str,
    headers: dict[str, str],
    query: dict[str, Any],
    body: Any,
    timeout_ms: int,
    follow_redirects: bool = False,
    binary_read_mode: BinaryReadMode = "never",
    max_redirects: int = DEFAULT_MAX_HTTP_REDIRECTS,
) -> tuple[int, dict[str, str], Any]:
    if profile.use_proxy:
        raise OutboundPolicyError(
            OutboundPolicyErrorCode.PROXY_NOT_ENABLED, "HTTP egress proxy routing is not enabled yet"
        )

    if profile.ip_policy_tier == IpPolicyTier.INTERNAL and profile.internal_gate is None:
        raise OutboundPolicyError(OutboundPolicyErrorCode.INTERNAL_GATE_REQUIRED)

    timeout = aiohttp.ClientTimeout(total=max(timeout_ms, 1) / 1000)
    request_content_type = next(
        (value for key, value in headers.items() if key.lower() == "content-type"),
        "",
    )
    current_url = url
    for redirect_count in range(max_redirects + 1):
        parsed_host = urlparse(current_url).hostname
        target = await validate_outbound_http_url(current_url, ip_policy_tier=profile.ip_policy_tier)
        if profile.ip_policy_tier == IpPolicyTier.INTERNAL:
            assert profile.internal_gate is not None
            if pinned_ips_require_tenant_allowlist(
                target.pinned_ips,
                ip_policy_tier=profile.ip_policy_tier,
            ):
                profile.internal_gate.assert_permitted(parsed_host, field="URL host")
        request_url = target.url
        tcp_connector = aiohttp_connector_for_target(target)
        request_kwargs: dict[str, Any] = {}
        if body is not None:
            if isinstance(body, aiohttp.FormData) or is_form_urlencoded_content_type(request_content_type):
                request_kwargs["data"] = body
            else:
                request_kwargs["json"] = body
        logger.info(
            "Outbound %s %s tier=%s",
            method,
            current_url,
            profile.ip_policy_tier,
        )
        try:
            async with aiohttp.ClientSession(timeout=timeout, connector=tcp_connector) as session:
                async with session.request(
                    method=method,
                    url=request_url,
                    headers=headers,
                    params=query if redirect_count == 0 else None,
                    allow_redirects=False,
                    **request_kwargs,
                ) as response:
                    if follow_redirects and is_redirect_http_status(response.status) and redirect_count < max_redirects:
                        location = response.headers.get("Location")
                        if location:
                            current_url = urljoin(current_url, location)
                            continue
                    return await _read_response(response, binary_read_mode=binary_read_mode)
        finally:
            await tcp_connector.close()

    raise OutboundPolicyError(
        OutboundPolicyErrorCode.INVALID_URL,
        f"Exceeded maximum HTTP redirects ({max_redirects}).",
    )


async def _read_response(
    response: aiohttp.ClientResponse,
    *,
    binary_read_mode: BinaryReadMode,
) -> tuple[int, dict[str, str], Any]:
    response_content_type = response.headers.get("Content-Type", "")
    as_binary = binary_read_mode == "force" or (
        binary_read_mode == "auto" and content_type_implies_binary(response_content_type)
    )
    if as_binary:
        return response.status, dict(response.headers), await response.read()
    text = await response.text()
    try:
        payload: Any = await response.json(content_type=None)
    except Exception:
        payload = text
    return response.status, dict(response.headers), payload
