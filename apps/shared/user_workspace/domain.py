"""User workspace file policy (suffix allowlist and size caps)."""

from __future__ import annotations

from apps.shared.common.path_scope import (  # noqa: F401 — domain re-exports
    DEFAULT_LIST_MAX_FILES,
    MAX_LIST_MAX_FILES,
    normalize_relative_path_prefix,
)

ALLOWED_USER_WORKSPACE_SUFFIXES: frozenset[str] = frozenset(
    {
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
    }
)

DEFAULT_READ_MAX_BYTES = 512_000
DEFAULT_WRITE_MAX_BYTES = 512_000
DEFAULT_WRITE_LOCK_TIMEOUT_SECONDS = 2.0


def normalize_workspace_path_prefix(path_prefix: str) -> str:
    return normalize_relative_path_prefix(path_prefix, root_label="user workspace")


def normalize_workspace_relative_path(path: str) -> str:
    """Normalize agent-supplied paths (strip, forward slashes, no leading ``/``)."""
    normalized = (path or "").strip().replace("\\", "/").lstrip("/")
    if not normalized:
        raise ValueError("path must be a non-empty relative path under the user workspace")
    return normalized