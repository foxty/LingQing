"""Host/path matching for OAuth URL protocol variants (no vendor-specific data)."""

from __future__ import annotations

from collections.abc import Sequence
from urllib.parse import urlsplit


def http_url_matches_allowed_host_and_path(
    url: str,
    *,
    allowed_hosts: Sequence[str],
    allowed_path: str,
) -> bool:
    """True when ``url`` uses an exact host from ``allowed_hosts`` and ``allowed_path`` (RFC path match)."""
    if not allowed_hosts or not allowed_path:
        return False
    parts = urlsplit(url) if "://" in url else None
    if parts is None:
        return False
    host = (parts.hostname or "").lower().rstrip(".")
    normalized_hosts = {item.lower().rstrip(".") for item in allowed_hosts}
    if host not in normalized_hosts:
        return False
    return parts.path.rstrip("/") == allowed_path.rstrip("/")
