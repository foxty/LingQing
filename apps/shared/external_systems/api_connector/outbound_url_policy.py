"""API connector outbound HTTP: path/base URL rules and infra egress profile mapping.

Used by ``execution``, ``service``, and ``schema_parser`` — not infra (connector-specific URL shape).
"""

from __future__ import annotations

import re
from urllib.parse import unquote, urljoin, urlparse

from apps.shared.common.exceptions import ValidationError
from apps.shared.infra.egress.profile import InternalEgressGate, IpPolicyTier, OutboundHttpProfile
from apps.shared.tenant.egress_policy import TenantEgressConfig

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


def ip_policy_tier_for_connector(allow_internal_traffic: bool) -> IpPolicyTier:
    if allow_internal_traffic:
        return IpPolicyTier.INTERNAL
    return IpPolicyTier.PUBLIC


def outbound_profile_for_connector(
    *,
    allow_internal_traffic: bool,
    tenant_egress: TenantEgressConfig | None,
) -> OutboundHttpProfile:
    tier = ip_policy_tier_for_connector(allow_internal_traffic)
    if tier != IpPolicyTier.INTERNAL:
        return OutboundHttpProfile(ip_policy_tier=tier)
    egress = tenant_egress or TenantEgressConfig()
    return OutboundHttpProfile(
        ip_policy_tier=tier,
        internal_gate=InternalEgressGate(
            enabled=egress.internal_connectors_enabled,
            domain_rules=egress.allowed_destination_domains,
        ),
    )
