"""aiohttp connector factory for pinned direct egress."""

from __future__ import annotations

import ipaddress
import socket

import aiohttp

from apps.shared.common.exceptions import ValidationError
from apps.shared.infra.egress.ssrf_policy import OutboundHttpTarget


class _FrozenHostResolver(aiohttp.abc.AbstractResolver):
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


def aiohttp_connector_for_target(target: OutboundHttpTarget) -> aiohttp.TCPConnector:
    resolver = _FrozenHostResolver(host=target.host, port=target.port, pinned_ips=target.pinned_ips)
    return aiohttp.TCPConnector(resolver=resolver, ttl_dns_cache=0)
