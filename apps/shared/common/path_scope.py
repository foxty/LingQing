"""Shared helpers for scoped relative paths (list filters, no I/O)."""

from __future__ import annotations

DEFAULT_LIST_MAX_FILES = 200
MAX_LIST_MAX_FILES = 500


def normalize_relative_path_prefix(path_prefix: str, *, root_label: str = "root") -> str:
    """Normalize optional list scope (empty string = tree root)."""
    raw = (path_prefix or "").strip().replace("\\", "/").strip("/")
    if not raw:
        return ""
    parts = [part for part in raw.split("/") if part and part != "."]
    if ".." in parts:
        raise ValueError(f"path_prefix must stay within {root_label}")
    return "/".join(parts)
