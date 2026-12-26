"""User workspace file policy (suffix allowlist and size caps)."""

from __future__ import annotations

import fnmatch
from pathlib import Path

from apps.shared.common.path_scope import (  # noqa: F401 — domain re-exports
    DEFAULT_LIST_MAX_FILES,
    MAX_LIST_MAX_FILES,
    normalize_relative_path_prefix,
)

# --- Policy ---
#
# Writes: one suffix allowlist + per-call max_bytes (text tools vs binary spool caps).
# Reads:  preview + serve keep suffix gates; owner download is auth + path + size only (no suffix).
# SERVE: byte reads for report publish/refresh closure and /reports/{id}/workspace/* assets.

_WORKSPACE_STATIC_ASSET_SUFFIXES: frozenset[str] = frozenset(
    {
        ".svg",
        ".png",
        ".jpg",
        ".jpeg",
        ".gif",
        ".webp",
        ".ico",
        ".mp4",
        ".webm",
        ".woff",
        ".woff2",
        ".map",
    }
)

_WORKSPACE_WEB_RENDER_SUFFIXES: frozenset[str] = frozenset(
    {
        ".html",
        ".htm",
        ".css",
        ".js",
        ".mjs",
        ".json",
        ".md",
        ".txt",
    }
)

ALLOWED_WORKSPACE_WRITE_SUFFIXES: frozenset[str] = frozenset(
    {
        # Text / code (agent tools)
        ".html",
        ".js",
        ".css",
        ".json",
        ".sql",
        ".md",
        ".py",
        ".txt",
        ".sh",
        ".yaml",
        ".yml",
        ".toml",
        ".csv",
        ".log",
        ".ts",
        ".tsx",
        "",
        # Binary / office (connector spool, exports)
        ".xlsx",
        ".xls",
        ".pdf",
        ".docx",
        ".doc",
        ".pptx",
        ".ppt",
        ".zip",
    }
)

DEFAULT_WRITE_MAX_BYTES = 512_000
DEFAULT_BINARY_WORKSPACE_WRITE_MAX_BYTES = 15_000_000

ALLOWED_WORKSPACE_SERVE_SUFFIXES: frozenset[str] = (
    ALLOWED_WORKSPACE_WRITE_SUFFIXES | _WORKSPACE_STATIC_ASSET_SUFFIXES | frozenset({".htm", ".mjs"})
)

ALLOWED_WORKSPACE_PREVIEW_SUFFIXES: frozenset[str] = _WORKSPACE_WEB_RENDER_SUFFIXES | _WORKSPACE_STATIC_ASSET_SUFFIXES

# Internal cap when scanning object keys for workspace search/grep (before glob filter / result cap).
WORKSPACE_ENUM_SCAN_MAX_KEYS = 50_000

DEFAULT_READ_MAX_BYTES = 512_000
DEFAULT_SERVE_MAX_BYTES = 5_242_880  # 5 MiB — preview and published report asset serve
# Owner download: match binary write cap (connector spool / exports can exceed preview limit).
DEFAULT_WORKSPACE_DOWNLOAD_MAX_BYTES = DEFAULT_BINARY_WORKSPACE_WRITE_MAX_BYTES
DEFAULT_WRITE_LOCK_TIMEOUT_SECONDS = 2.0


def normalize_workspace_path_prefix(path_prefix: str) -> str:
    return normalize_relative_path_prefix(path_prefix, root_label="user workspace")


def relative_path_matches_glob(relative_path: str, glob_pattern: str) -> bool:
    """Workspace listing search: basename glob, full-path glob, or plain substring."""
    pattern = glob_pattern.strip()
    if not pattern:
        return True
    name = Path(relative_path).name
    if fnmatch.fnmatch(name, pattern):
        return True
    if fnmatch.fnmatch(relative_path, pattern):
        return True
    if any(ch in pattern for ch in "*?[]"):
        wrapped = f"*{pattern}*"
        return fnmatch.fnmatch(relative_path, wrapped) or fnmatch.fnmatch(name, wrapped)
    return pattern.lower() in relative_path.lower()


def _strip_surrounding_quotes(value: str) -> str:
    """Undo common LLM/JSON over-quoting (e.g. ``"threads/foo.pptx"`` as the path string)."""
    text = value.strip()
    while len(text) >= 2 and text[0] == text[-1] and text[0] in "\"'":
        text = text[1:-1].strip()
    return text


def normalize_workspace_relative_path(path: str) -> str:
    """Normalize agent-supplied paths (strip, forward slashes, no leading ``/``)."""
    normalized = _strip_surrounding_quotes(path or "").replace("\\", "/").lstrip("/")
    if not normalized:
        raise ValueError("path must be a non-empty relative path under the user workspace")
    parts = [part for part in normalized.split("/") if part and part != "."]
    if ".." in parts:
        raise ValueError("path must stay within the user workspace")
    return "/".join(parts)


RESERVED_WORKSPACE_PREFIX = ".cache/"


def is_reserved_workspace_path(relative_path: str) -> bool:
    """True for internal workspace cache trees (hidden from agent list/grep and ``file_ref``)."""
    normalized = (relative_path or "").strip().replace("\\", "/").lstrip("/")
    return normalized == ".cache" or normalized.startswith(RESERVED_WORKSPACE_PREFIX)
