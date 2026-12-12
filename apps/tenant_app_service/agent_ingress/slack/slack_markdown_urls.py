"""URL resolution and mrkdwn helpers for outbound Slack agent replies."""

from __future__ import annotations

import re

_CODE_PLACEHOLDER = "\x00SLACK_CODE_{}\x00"
_LINK_PLACEHOLDER = "\x00SLACK_LINK_{}\x00"
_LINK_PATTERN = re.compile(r"(?<!!)\[([^\]]+)\]\(([^)]+)\)")
_IMAGE_PATTERN = re.compile(r"!\[([^\]]*)\]\(([^)]+)\)")
_BROKEN_IMAGE_LINK_PATTERN = re.compile(r"!(?:<)?([^|>]+)\|([^>]+)>")
_SLACK_RELATIVE_LINK_PATTERN = re.compile(r"<(/[^|>]+)\|([^>]+)>")
_HEADER_PATTERN = re.compile(r"^#{1,6}\s+(.+)$", re.MULTILINE)
_BOLD_PATTERN = re.compile(r"\*\*(.+?)\*\*|__(.+?)__")
_TABLE_ROW_PATTERN = re.compile(r"^\|[\s\-:|]+\|$")
_CODE_FENCE_PATTERN = re.compile(r"```[\s\S]*?```|`[^`\n]+`")
_EMOJI_SHORTCODE_PATTERN = re.compile(r":([a-z0-9_+-]+):")

_EMOJI_SHORTCODE_MAP: dict[str, str] = {
    "white_check_mark": "✅",
    "chart_with_downwards_trend": "📉",
    "chart_with_upwards_trend": "📈",
    "date": "📅",
    "department_store": "🏬",
    "earth_asia": "🌏",
    "page_facing_up": "📄",
    "bar_chart": "📊",
    "warning": "⚠️",
    "x": "❌",
}


def preprocess_slack_markdown_source(
    text: str,
    *,
    portal_origin: str | None = None,
    api_origin: str | None = None,
) -> str:
    """Normalize agent quirks before the regex mrkdwn fallback."""
    return _BROKEN_IMAGE_LINK_PATTERN.sub(
        lambda m: chart_slack_link(m.group(1), m.group(2), portal_origin, api_origin),
        text,
    )


def preprocess_for_gfm_walker(
    text: str,
    *,
    portal_origin: str | None = None,
    api_origin: str | None = None,
) -> str:
    """Normalize agent quirks before the shared GFM walker."""
    converted = _BROKEN_IMAGE_LINK_PATTERN.sub(
        lambda m: f"![{m.group(2)}]({resolve_url(m.group(1), portal_origin, api_origin)})",
        text,
    )
    return _SLACK_RELATIVE_LINK_PATTERN.sub(
        lambda m: f"[{m.group(2)}]({m.group(1)})",
        converted,
    )


def regex_mrkdwn_fallback(
    text: str,
    *,
    portal_origin: str | None = None,
    api_origin: str | None = None,
    skip_preprocess: bool = False,
) -> str:
    """Legacy regex mrkdwn when the GFM walker cannot parse the source."""
    if not text or not text.strip():
        return text

    converted = (
        text
        if skip_preprocess
        else preprocess_slack_markdown_source(text, portal_origin=portal_origin, api_origin=api_origin)
    )
    protected, code_spans = _protect_code_spans(converted)
    protected, link_spans = _convert_images_and_links(protected, portal_origin, api_origin)
    converted = _HEADER_PATTERN.sub(r"*\1*", protected)
    converted = _BOLD_PATTERN.sub(lambda m: f"*{m.group(1) or m.group(2)}*", converted)
    converted = _simplify_markdown_tables(converted)
    converted = _restore_link_spans(converted, link_spans)
    converted = _restore_code_spans(converted, code_spans)
    return replace_emoji_shortcodes(converted)


def chart_slack_link(
    url: str,
    label: str,
    portal_origin: str | None,
    api_origin: str | None,
) -> str:
    resolved = resolve_url(url, portal_origin, api_origin)
    title = label.strip() or "Chart"
    return f"📊 {_slack_link(resolved, title)}"


def resolve_url(url: str, portal_origin: str | None, api_origin: str | None) -> str:
    cleaned = url.strip()
    if cleaned.startswith(("http://", "https://")):
        return _rewrite_localhost_origin(cleaned, api_origin, portal_origin)
    if cleaned.startswith("/reports"):
        return _join_origin(portal_origin, cleaned)
    if cleaned.startswith("/documents/"):
        return _join_origin(api_origin, cleaned)
    if cleaned.startswith(("/static/", "/api/static/", "/api/")):
        path = cleaned.removeprefix("/api") if cleaned.startswith("/api/") else cleaned
        return _join_origin(api_origin, path)
    return cleaned


def replace_emoji_shortcodes(text: str) -> str:
    def _replace(match: re.Match[str]) -> str:
        name = match.group(1)
        return _EMOJI_SHORTCODE_MAP.get(name, match.group(0))

    return _EMOJI_SHORTCODE_PATTERN.sub(_replace, text)


def _slack_link(url: str, label: str) -> str:
    return f"<{url}|{label}>"


def _join_origin(origin: str | None, path: str) -> str:
    if not origin:
        return path
    return f"{origin.rstrip('/')}{path}"


def _rewrite_localhost_origin(url: str, api_origin: str | None, portal_origin: str | None) -> str:
    for local_origin in ("http://localhost:8000", "http://127.0.0.1:8000"):
        if url.startswith(local_origin) and api_origin:
            return url.replace(local_origin, api_origin.rstrip("/"), 1)
    for local_origin in ("http://localhost:5173", "http://127.0.0.1:5173"):
        if url.startswith(local_origin) and portal_origin:
            return url.replace(local_origin, portal_origin.rstrip("/"), 1)
    return url


def _convert_images_and_links(
    text: str,
    portal_origin: str | None,
    api_origin: str | None,
) -> tuple[str, list[str]]:
    link_spans: list[str] = []

    def _store_link(link_text: str) -> str:
        link_spans.append(link_text)
        return _LINK_PLACEHOLDER.format(len(link_spans) - 1)

    text = _IMAGE_PATTERN.sub(
        lambda m: _store_link(chart_slack_link(m.group(2), m.group(1) or "Chart", portal_origin, api_origin)),
        text,
    )
    text = _LINK_PATTERN.sub(
        lambda m: _store_link(_slack_link(resolve_url(m.group(2), portal_origin, api_origin), m.group(1))),
        text,
    )
    text = _SLACK_RELATIVE_LINK_PATTERN.sub(
        lambda m: _store_link(_slack_link(resolve_url(m.group(1), portal_origin, api_origin), m.group(2))),
        text,
    )
    return text, link_spans


def _restore_link_spans(text: str, link_spans: list[str]) -> str:
    for index, original in enumerate(link_spans):
        text = text.replace(_LINK_PLACEHOLDER.format(index), original)
    return text


def _protect_code_spans(text: str) -> tuple[str, list[str]]:
    code_spans: list[str] = []

    def _replace(match: re.Match[str]) -> str:
        code_spans.append(match.group(0))
        return _CODE_PLACEHOLDER.format(len(code_spans) - 1)

    return _CODE_FENCE_PATTERN.sub(_replace, text), code_spans


def _restore_code_spans(text: str, code_spans: list[str]) -> str:
    for index, original in enumerate(code_spans):
        text = text.replace(_CODE_PLACEHOLDER.format(index), original)
    return text


def _simplify_markdown_tables(text: str) -> str:
    """Turn markdown table rows into bullet lines Slack can read."""
    lines: list[str] = []
    for line in text.splitlines():
        stripped = line.strip()
        if not (stripped.startswith("|") and stripped.endswith("|")):
            lines.append(line)
            continue
        if _TABLE_ROW_PATTERN.match(stripped):
            continue
        cells = [cell.strip() for cell in stripped.strip("|").split("|") if cell.strip()]
        if cells:
            lines.append(f"• {' · '.join(cells)}")
    return "\n".join(lines)
