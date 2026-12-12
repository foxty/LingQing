"""Plain-text normalization for chart titles (agent tool inputs)."""

from __future__ import annotations

import html
import re

_KNOWN_TAGS = (
    "a|abbr|b|big|blockquote|br|code|del|div|em|font|h[1-6]|hr|i|img|ins|li|mark|ol|p|pre|"
    "s|small|span|strike|strong|sub|sup|table|tbody|td|th|thead|tr|u|ul|"
    "svg|script|style|iframe|object|embed|link|meta|form|input|button|"
    "video|audio|source|math|template|details|summary|center|marquee|body|html|head|title"
)
_TAG_RE = re.compile(rf"<\s*/?\s*(?:{_KNOWN_TAGS})\b[^>]*>", re.IGNORECASE)
_COMMENT_RE = re.compile(r"<!--.*?-->", re.DOTALL)
_MAX_STRIP_PASSES = 8


def _collapse_ws(text: str) -> str:
    return " ".join(text.split())


def strip_chart_html_markup(text: str) -> str:
    """Remove HTML-like tags and decode entities; leave plain text for Plotly titles."""
    plain = text or ""
    for _ in range(_MAX_STRIP_PASSES):
        prev = plain
        plain = html.unescape(plain)
        plain = _COMMENT_RE.sub(" ", plain)
        plain = _TAG_RE.sub(" ", plain)
        if plain == prev:
            break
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
