"""Reduce HTML uploads to readable text before caching and tool paging."""

from __future__ import annotations

import html as html_module
import re

_SCRIPT_STYLE = re.compile(r"<(script|style)\b[^>]*>.*?</\1>", re.IGNORECASE | re.DOTALL)
_TAGS = re.compile(r"<[^>]+>")
_WS = re.compile(r"\s+")


def normalize_html_for_extraction(raw: str) -> str:
    """Drop script/style blocks and tags; collapse whitespace for document mode."""
    without_blocks = _SCRIPT_STYLE.sub(" ", raw)
    plain = _TAGS.sub(" ", without_blocks)
    plain = html_module.unescape(plain)
    return _WS.sub(" ", plain).strip()
