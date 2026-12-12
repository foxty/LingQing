"""HTTP SSRF validation and DNS pinning (data plane). See ``policy.py`` for class rules."""

from __future__ import annotations

import asyncio
import ipaddress
import socket
from dataclasses import dataclass
from urllib.parse import urlparse

from apps.shared.infra.egress.errors import OutboundPolicyError, OutboundPolicyErrorCode
from apps.shared.infra.egress.profile import IpPolicyTier

# Carrier-grade NAT / RFC6598; includes cloud metadata such as 100.100.100.200 (Aliyun).
_BLOCKED_NETWORKS = (
    ipaddress.ip_network("100.64.0.0/10"),
    ipaddress.ip_network("169.254.0.0/16"),
)


@dataclass(frozen=True)
class OutboundHttpTarget:
    """Validated outbound URL with DNS pinned for direct aiohttp connections."""

    url: str
    host: str
    port: int
    pinned_ips: tuple[str, ...]


def _normalize_ip(ip: ipaddress.IPv4Address | ipaddress.IPv6Address) -> ipaddress.IPv4Address | ipaddress.IPv6Address:
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped is not None:
        return ip.ipv4_mapped
    return ip


def _is_disallowed_ip(
    ip: ipaddress.IPv4Address | ipaddress.IPv6Address,
    *,
    ip_policy_tier: IpPolicyTier = IpPolicyTier.PUBLIC,
) -> bool:
    normalized = _normalize_ip(ip)
    if any(normalized in network for network in _BLOCKED_NETWORKS):
        return True
    if normalized.is_loopback or normalized.is_link_local or normalized.is_multicast or normalized.is_unspecified:
        return True
    if ip_policy_tier == IpPolicyTier.INTERNAL:
        return normalized.is_reserved
    return normalized.is_reserved or normalized.is_private


def _reject_disallowed_ip(
    ip: ipaddress.IPv4Address | ipaddress.IPv6Address,
    *,
    context: str,
    ip_policy_tier: IpPolicyTier = IpPolicyTier.PUBLIC,
) -> None:
    if not _is_disallowed_ip(ip, ip_policy_tier=ip_policy_tier):
        return
    normalized = _normalize_ip(ip)
    if ip_policy_tier == IpPolicyTier.PUBLIC and (normalized.is_private or normalized.is_reserved):
        raise OutboundPolicyError(
            OutboundPolicyErrorCode.PRIVATE_NETWORK_BLOCKED,
            f"{context} resolves to a disallowed address",
        )
    raise OutboundPolicyError(
        OutboundPolicyErrorCode.SSRF_RESTRICTED_ADDRESS,
        f"{context} resolves to a disallowed address",
    )


def parse_http_url(url: str) -> tuple[str, str, int, str]:
    parsed = urlparse(url)
    if parsed.scheme not in {"http", "https"}:
        raise OutboundPolicyError(OutboundPolicyErrorCode.INVALID_URL, "Only http/https URLs are supported")
    host = parsed.hostname
    if not host:
        raise OutboundPolicyError(OutboundPolicyErrorCode.INVALID_URL, "Invalid URL: missing host")
    port = parsed.port or (443 if parsed.scheme == "https" else 80)
    path = parsed.path or "/"
    if parsed.params:
        path = f"{path};{parsed.params}"
    if parsed.query:
        path = f"{path}?{parsed.query}"
    if parsed.fragment:
        path = f"{path}#{parsed.fragment}"
    return parsed.scheme, host, port, path


async def _resolve_host_ips(
    host: str, port: int, *, ip_policy_tier: IpPolicyTier = IpPolicyTier.PUBLIC
) -> tuple[str, ...]:
    try:
        literal = ipaddress.ip_address(host)
    except ValueError:
        literal = None

    if literal is not None:
        _reject_disallowed_ip(literal, context="URL host", ip_policy_tier=ip_policy_tier)
        return (str(literal),)

    loop = asyncio.get_running_loop()
    try:
        infos = await loop.getaddrinfo(
            host,
            port,
            type=socket.SOCK_STREAM,
            proto=socket.IPPROTO_TCP,
        )
    except socket.gaierror as exc:
        raise OutboundPolicyError(
            OutboundPolicyErrorCode.DNS_RESOLUTION_FAILED,
            f"Failed to resolve host {host}",
        ) from exc

    if not infos:
        raise OutboundPolicyError(
            OutboundPolicyErrorCode.DNS_RESOLUTION_FAILED,
            f"Failed to resolve host {host}",
        )

    pinned: list[str] = []
    for family, socktype, proto, _canonname, sockaddr in infos:
        del family, socktype, proto, _canonname
        ip_str = sockaddr[0]
        ip = ipaddress.ip_address(ip_str)
        _reject_disallowed_ip(ip, context=f"Host {host}", ip_policy_tier=ip_policy_tier)
        if ip_str not in pinned:
            pinned.append(ip_str)
    return tuple(pinned)


def validate_outbound_http_url_config(url: str, *, ip_policy_tier: IpPolicyTier = IpPolicyTier.PUBLIC) -> None:
    """Structure plus literal IP denylist (no DNS lookup)."""
    _, host, _, _ = parse_http_url(url)
    try:
        literal = ipaddress.ip_address(host)
    except ValueError:
        return
    _reject_disallowed_ip(literal, context="URL host", ip_policy_tier=ip_policy_tier)


def pinned_ips_require_tenant_allowlist(
    pinned_ips: tuple[str, ...],
    *,
    ip_policy_tier: IpPolicyTier = IpPolicyTier.PUBLIC,
) -> bool:
    """True when internal tier traffic targets a private address (tenant allowlist required)."""
    if ip_policy_tier != IpPolicyTier.INTERNAL:
        return False
    if not pinned_ips:
        return True
    for ip_str in pinned_ips:
        ip = _normalize_ip(ipaddress.ip_address(ip_str))
        if ip.is_private:
            return True
    return False


async def validate_outbound_http_url(
    url: str,
    *,
    ip_policy_tier: IpPolicyTier = IpPolicyTier.PUBLIC,
    resolve_dns: bool = True,
) -> OutboundHttpTarget:
    validate_outbound_http_url_config(url, ip_policy_tier=ip_policy_tier)
    _, host, port, _ = parse_http_url(url)
    if not resolve_dns:
        return OutboundHttpTarget(url=url, host=host, port=port, pinned_ips=())
    pinned_ips = await _resolve_host_ips(host, port, ip_policy_tier=ip_policy_tier)
    return OutboundHttpTarget(url=url, host=host, port=port, pinned_ips=pinned_ips)
