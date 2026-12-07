"""Unified outbound HTTP URL policy for API connector egress."""

from __future__ import annotations

import asyncio
import ipaddress
import re
import socket
from dataclasses import dataclass
from urllib.parse import unquote, urljoin, urlparse

import aiohttp

from apps.shared.common.exceptions import ValidationError

# Carrier-grade NAT / RFC6598; includes cloud metadata such as 100.100.100.200 (Aliyun).
_BLOCKED_NETWORKS = (
    ipaddress.ip_network("100.64.0.0/10"),
    ipaddress.ip_network("169.254.0.0/16"),
)


@dataclass(frozen=True)
class OutboundHttpTarget:
    """Validated outbound URL with DNS pinned for the aiohttp connector."""

    url: str
    host: str
    port: int
    pinned_ips: tuple[str, ...]


class _FrozenHostResolver(aiohttp.abc.AbstractResolver):
    """Return only pre-validated addresses for a single host (no re-resolve)."""

    def __init__(self, *, host: str, port: int, pinned_ips: tuple[str, ...]) -> None:
        self._host = host.lower().rstrip(".")
        self._port = port
        self._pinned_ips = pinned_ips

    async def resolve(
        self,
        host: str,
        port: int = 0,
        family: int = socket.AF_INET,
    ) -> list[dict[str, object]]:
        if host.lower().rstrip(".") != self._host:
            raise ValidationError("Unexpected outbound host during DNS resolution")
        effective_port = port or self._port
        result: list[dict[str, object]] = []
        for ip in self._pinned_ips:
            addr = ipaddress.ip_address(ip)
            addr_family = socket.AF_INET6 if isinstance(addr, ipaddress.IPv6Address) else socket.AF_INET
            if family not in {0, socket.AF_UNSPEC, addr_family}:
                continue
            result.append(
                {
                    "hostname": host,
                    "host": ip,
                    "port": effective_port,
                    "family": addr_family,
                    "proto": socket.IPPROTO_TCP,
                    "flags": socket.AI_NUMERICHOST,
                }
            )
        if not result:
            raise ValidationError(f"No usable addresses for host {host}")
        return result

    async def close(self) -> None:
        return None


_SEGMENT_SPLIT = re.compile(r"[/\\]+")


def _reject_dot_path_segments(value: str, *, field: str) -> None:
    decoded = unquote(value)
    for part in _SEGMENT_SPLIT.split(decoded):
        if part in (".", ".."):
            raise ValidationError(f"{field} must not contain '.' or '..' path segments")


def assert_connector_relative_path(value: str, *, field: str) -> str:
    """Reject absolute URLs and scheme-relative paths in connector path segments."""
    if value is None:
        raise ValidationError(f"{field} is required")
    segment = value.strip()
    if not segment:
        raise ValidationError(f"{field} cannot be empty")
    if "://" in segment:
        raise ValidationError(f"{field} must be a relative path, not an absolute URL")
    if segment.startswith("//"):
        raise ValidationError(f"{field} must be a relative path, not a scheme-relative URL")
    parsed = urlparse(segment)
    if parsed.scheme or parsed.netloc:
        raise ValidationError(f"{field} must be a relative path without a host")
    _reject_dot_path_segments(segment, field=field)
    return segment


def _connector_base_path_prefix(base_url: str) -> str:
    base_path = urlparse(base_url).path or "/"
    if base_path == "/":
        return "/"
    return base_path.rstrip("/")


def _assert_path_under_base_prefix(*, base_url: str, absolute_url: str) -> None:
    base_prefix = _connector_base_path_prefix(base_url)
    if base_prefix == "/":
        return
    result_path = urlparse(absolute_url).path or "/"
    if result_path != base_prefix and not result_path.startswith(base_prefix + "/"):
        raise ValidationError("path escapes connector base URL path prefix")


def assert_rendered_path_under_template(path_template: str, rendered_path: str) -> None:
    """Ensure rendered path stays under the static literal prefix of the operation template."""
    static_prefix = path_template.split("{", 1)[0]
    if not static_prefix:
        return
    if not rendered_path.startswith(static_prefix):
        raise ValidationError("path escapes operation path template prefix")


def build_connector_absolute_url(base_url: str, relative_path: str) -> str:
    assert_connector_relative_path(relative_path, field="path")
    absolute_url = urljoin(base_url.rstrip("/") + "/", relative_path.lstrip("/"))
    _assert_path_under_base_prefix(base_url=base_url, absolute_url=absolute_url)
    return absolute_url


def _normalize_ip(ip: ipaddress.IPv4Address | ipaddress.IPv6Address) -> ipaddress.IPv4Address | ipaddress.IPv6Address:
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped is not None:
        return ip.ipv4_mapped
    return ip


def _is_disallowed_ip(ip: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    normalized = _normalize_ip(ip)
    if any(normalized in network for network in _BLOCKED_NETWORKS):
        return True
    return (
        normalized.is_loopback
        or normalized.is_link_local
        or normalized.is_private
        or normalized.is_reserved
        or normalized.is_multicast
        or normalized.is_unspecified
    )


def _reject_disallowed_ip(ip: ipaddress.IPv4Address | ipaddress.IPv6Address, *, context: str) -> None:
    if _is_disallowed_ip(ip):
        raise ValidationError(f"{context} resolves to a disallowed address")


def _parse_http_url(url: str) -> tuple[str, str, int, str]:
    parsed = urlparse(url)
    if parsed.scheme not in {"http", "https"}:
        raise ValidationError("Only http/https URLs are supported")
    host = parsed.hostname
    if not host:
        raise ValidationError("Invalid URL: missing host")
    port = parsed.port or (443 if parsed.scheme == "https" else 80)
    path = parsed.path or "/"
    if parsed.params:
        path = f"{path};{parsed.params}"
    if parsed.query:
        path = f"{path}?{parsed.query}"
    if parsed.fragment:
        path = f"{path}#{parsed.fragment}"
    return parsed.scheme, host, port, path


async def _resolve_host_ips(host: str, port: int) -> tuple[str, ...]:
    try:
        literal = ipaddress.ip_address(host)
    except ValueError:
        literal = None

    if literal is not None:
        _reject_disallowed_ip(literal, context="URL host")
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
        raise ValidationError(f"Failed to resolve host {host}") from exc

    if not infos:
        raise ValidationError(f"Failed to resolve host {host}")

    pinned: list[str] = []
    for family, socktype, proto, _canonname, sockaddr in infos:
        del family, socktype, proto, _canonname
        ip_str = sockaddr[0]
        ip = ipaddress.ip_address(ip_str)
        _reject_disallowed_ip(ip, context=f"Host {host}")
        if ip_str not in pinned:
            pinned.append(ip_str)
    return tuple(pinned)


def validate_outbound_http_url_config(url: str) -> None:
    """Connector config validation: structure plus literal IP denylist (no DNS lookup)."""
    _, host, _, _ = _parse_http_url(url)
    try:
        literal = ipaddress.ip_address(host)
    except ValueError:
        return
    _reject_disallowed_ip(literal, context="URL host")


async def validate_outbound_http_url(url: str) -> OutboundHttpTarget:
    """Request-time validation: config checks, async DNS resolution, and address pinning."""
    validate_outbound_http_url_config(url)
    _, host, port, _ = _parse_http_url(url)
    pinned_ips = await _resolve_host_ips(host, port)
    return OutboundHttpTarget(url=url, host=host, port=port, pinned_ips=pinned_ips)


def outbound_connector_for_target(target: OutboundHttpTarget) -> aiohttp.TCPConnector:
    resolver = _FrozenHostResolver(host=target.host, port=target.port, pinned_ips=target.pinned_ips)
    return aiohttp.TCPConnector(resolver=resolver, ttl_dns_cache=0)
