"""Shared infrastructure: outbound HTTP engine (SSRF + transport).

Callers build ``OutboundHttpProfile`` (see ``profile``) in the application layer.
Tenant settings mapping: ``apps.shared.tenant.egress_policy`` + ``api_connector.outbound_url_policy``.
Overview: ``profile`` module docstring and ``AGENTS.md``.
"""

from apps.shared.infra.egress.profile import (
    InternalEgressGate,
    IpPolicyTier,
    OutboundHttpProfile,
    host_matches_allowlist,
)
from apps.shared.infra.egress.ssrf_policy import (
    OutboundHttpTarget,
    validate_outbound_http_url,
    validate_outbound_http_url_config,
)
from apps.shared.infra.egress.transport import outbound_http_request

__all__ = [
    "InternalEgressGate",
    "IpPolicyTier",
    "OutboundHttpProfile",
    "OutboundHttpTarget",
    "host_matches_allowlist",
    "outbound_http_request",
    "validate_outbound_http_url",
    "validate_outbound_http_url_config",
]
