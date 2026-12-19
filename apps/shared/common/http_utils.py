"""Small HTTP helpers shared by egress transport and API connectors."""

from __future__ import annotations

# Cap manual redirect loops (SSRF egress re-validates each hop). Aligns with common client defaults.
DEFAULT_MAX_HTTP_REDIRECTS = 8

_HTTP_REDIRECT_STATUS_CODES = frozenset({301, 302, 303, 307, 308})

_FORM_URLENCODED = "application/x-www-form-urlencoded"


def normalize_media_type(content_type: str) -> str:
    """Return primary MIME type without parameters (e.g. charset)."""
    return (content_type or "").split(";")[0].strip().lower()


def is_form_urlencoded_content_type(content_type: str) -> bool:
    return normalize_media_type(content_type) == _FORM_URLENCODED


def is_redirect_http_status(status_code: int) -> bool:
    return status_code in _HTTP_REDIRECT_STATUS_CODES


def content_type_implies_binary(content_type: str) -> bool:
    """True when the body should be read as raw bytes rather than JSON/text."""
    ct = normalize_media_type(content_type)
    if not ct or ct in {"application/json", "text/json"}:
        return False
    return not ct.startswith("text/")
