"""Helpers for workspace-backed report display titles."""

from __future__ import annotations

import re

from apps.shared.report.domain import REPORT_TITLE_MAX_LENGTH

_MAX_TITLE_LEN = REPORT_TITLE_MAX_LENGTH
_HTML_TITLE_SCAN_BYTES = 50_000
_PLACEHOLDER_TITLES = frozenset({"index", "main", "home", "report", "default"})


def sanitize_report_title(value: str, *, max_length: int = _MAX_TITLE_LEN) -> str:
    """Collapse whitespace, strip, and cap length for library display titles."""
    cleaned = " ".join((value or "").split()).strip()
    if not cleaned:
        return "Report"
    return cleaned[:max_length]


def extract_html_document_title(html: str, *, max_length: int = _MAX_TITLE_LEN) -> str | None:
    """Parse the first HTML ``<title>`` and return a sanitized title."""
    if not html:
        return None
    snippet = html[:_HTML_TITLE_SCAN_BYTES]
    match = re.search(r"<title[^>]*>\s*([^<]+?)\s*</title>", snippet, flags=re.IGNORECASE | re.DOTALL)
    if not match:
        return None
    return sanitize_report_title(match.group(1), max_length=max_length)


def resolve_workspace_report_title(
    *,
    requested_title: str,
    html_content: str | None,
) -> str:
    """Use an explicit non-placeholder title; otherwise HTML ``<title>`` when present."""
    requested = sanitize_report_title(requested_title)
    doc_title = extract_html_document_title(html_content) if html_content else None
    if doc_title and requested.lower() in _PLACEHOLDER_TITLES:
        return doc_title
    return requested
