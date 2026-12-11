"""Plain-text normalization for chart titles (agent tool inputs)."""

from __future__ import annotations

import html
import re

_TAG_RE = re.compile(r"<[^>]*>")


def _collapse_ws(text: str) -> str:
    return " ".join(text.split())


def strip_chart_html_markup(text: str) -> str:
    """Remove HTML-like tags and decode entities; leave plain text for Plotly titles."""
    plain = html.unescape(text or "")
    plain = _TAG_RE.sub(" ", plain)
    return _collapse_ws(plain)


def prepare_chart_title_fields(title: str, subtitle: str | None = None) -> tuple[str, str | None]:
    """Strip any HTML-like markup from agent title/subtitle before Plotly layout adds its own tags."""
    main = strip_chart_html_markup(title)
    sub: str | None = None
    if subtitle and subtitle.strip():
        sub = strip_chart_html_markup(subtitle) or None

    if not main and sub:
        main, sub = sub, None

    return main or "Chart", sub
