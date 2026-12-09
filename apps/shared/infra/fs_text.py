"""Filesystem text search helpers (grep under a rooted directory)."""

from __future__ import annotations

import re
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

from apps.shared.common.path_scope import (
    DEFAULT_LIST_MAX_FILES,
    MAX_LIST_MAX_FILES,
    normalize_relative_path_prefix,
)
from apps.shared.user_workspace.domain import relative_path_matches_glob

DEFAULT_GREP_MAX_MATCHES = 100
MAX_GREP_MAX_MATCHES = 500
DEFAULT_GREP_MAX_FILE_BYTES = 512_000
MAX_GREP_LINE_CHARS = 500


def resolve_path_under_root(root: Path, relative_path: str, *, root_label: str = "root") -> Path:
    """Resolve a relative path and ensure it stays under ``root``."""
    rel_path = Path(relative_path)
    if rel_path.is_absolute():
        raise ValueError(f"Path '{relative_path}' must be relative to {root_label}")
    root_resolved = root.resolve()
    target = (root_resolved / rel_path).resolve()
    if not target.is_relative_to(root_resolved):
        raise ValueError(f"Path '{relative_path}' is outside {root_label}")
    return target


def write_utf8_file_atomic(file_path: Path, content: str) -> None:
    """Write UTF-8 text via a temp file in the same directory, then atomically replace the target."""
    file_path.parent.mkdir(parents=True, exist_ok=True)
    temp_path = file_path.with_suffix(file_path.suffix + ".tmp")
    temp_path.write_text(content, encoding="utf-8")
    temp_path.replace(file_path)


def list_relative_files(root: Path) -> list[str]:
    """List file paths relative to ``root`` (sorted posix paths)."""
    root_resolved = root.resolve()
    files: list[str] = []
    for path in root_resolved.rglob("*"):
        if path.is_file():
            files.append(path.relative_to(root_resolved).as_posix())
    files.sort()
    return files


def list_scoped_relative_files(
    root: Path,
    *,
    path_prefix: str = "",
    name_glob: str | None = None,
    max_files: int = DEFAULT_LIST_MAX_FILES,
    root_label: str = "root",
) -> dict[str, Any]:
    """List paths under ``root`` with optional subdir prefix, basename glob, and cap."""
    prefix = normalize_relative_path_prefix(path_prefix, root_label=root_label)
    glob_pattern = (name_glob or "").strip() or None
    cap = min(max(1, int(max_files)), MAX_LIST_MAX_FILES)

    matched: list[str] = []
    for rel in list_relative_files(root):
        if prefix and not (rel == prefix or rel.startswith(f"{prefix}/")):
            continue
        if glob_pattern is not None and not relative_path_matches_glob(rel, glob_pattern):
            continue
        matched.append(rel)

    truncated = len(matched) > cap
    return {
        "files": matched[:cap],
        "path_prefix": prefix,
        "name_glob": glob_pattern,
        "truncated": truncated,
        "total_matched": len(matched),
    }


def grep_files_under_root(
    root: Path,
    relative_paths: Sequence[str],
    pattern: str,
    *,
    resolve_relative: Callable[[Path, str], Path],
    case_insensitive: bool = False,
    max_matches: int = DEFAULT_GREP_MAX_MATCHES,
    max_file_bytes: int = DEFAULT_GREP_MAX_FILE_BYTES,
    max_line_chars: int = MAX_GREP_LINE_CHARS,
    allowed_suffixes: frozenset[str] | None = None,
) -> dict[str, Any]:
    """Search UTF-8 file contents under ``root`` using a Python regex.

    ``relative_paths`` are traversed in sorted order. Files outside ``allowed_suffixes``
    (when set) are skipped. Oversized or unreadable files are skipped without failing.
    """
    raw = (pattern or "").strip()
    if not raw:
        raise ValueError("pattern must not be empty")

    capped = min(max(1, int(max_matches)), MAX_GREP_MAX_MATCHES)
    try:
        rx = re.compile(raw, flags=re.IGNORECASE if case_insensitive else 0)
    except re.error as e:
        raise ValueError(f"Invalid regex: {e}") from e

    matches: list[dict[str, Any]] = []
    truncated = False
    root_resolved = root.resolve()

    for rel in sorted(relative_paths):
        if truncated:
            break
        try:
            file_path = resolve_relative(root_resolved, rel)
        except ValueError:
            continue
        if allowed_suffixes is not None and file_path.suffix.lower() not in allowed_suffixes:
            continue
        try:
            st = file_path.stat()
        except OSError:
            continue
        if st.st_size > max_file_bytes:
            continue
        try:
            text = file_path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            continue
        for line_no, line in enumerate(text.splitlines(), start=1):
            if rx.search(line):
                line_out = line if len(line) <= max_line_chars else line[:max_line_chars] + "…"
                matches.append({"path": rel, "line": line_no, "text": line_out})
                if len(matches) >= capped:
                    truncated = True
                    break
        if truncated:
            break

    return {"pattern": raw, "matches": matches, "truncated": truncated}


def grep_utf8_text_in_relative_files(
    relative_paths: Sequence[str],
    pattern: str,
    *,
    read_text: Callable[[str], str | None],
    allowed_suffixes: frozenset[str] | None = None,
    case_insensitive: bool = False,
    max_matches: int = DEFAULT_GREP_MAX_MATCHES,
    max_line_chars: int = MAX_GREP_LINE_CHARS,
) -> dict[str, Any]:
    """Like ``grep_files_under_root`` but content is loaded via ``read_text(rel)`` (e.g. ObjectStore)."""
    raw = (pattern or "").strip()
    if not raw:
        raise ValueError("pattern must not be empty")

    capped = min(max(1, int(max_matches)), MAX_GREP_MAX_MATCHES)
    try:
        rx = re.compile(raw, flags=re.IGNORECASE if case_insensitive else 0)
    except re.error as e:
        raise ValueError(f"Invalid regex: {e}") from e

    matches: list[dict[str, Any]] = []
    truncated = False

    for rel in sorted(relative_paths):
        if truncated:
            break
        if allowed_suffixes is not None and Path(rel).suffix.lower() not in allowed_suffixes:
            continue
        text = read_text(rel)
        if text is None:
            continue
        for line_no, line in enumerate(text.splitlines(), start=1):
            if rx.search(line):
                line_out = line if len(line) <= max_line_chars else line[:max_line_chars] + "…"
                matches.append({"path": rel, "line": line_no, "text": line_out})
                if len(matches) >= capped:
                    truncated = True
                    break
        if truncated:
            break

    return {"pattern": raw, "matches": matches, "truncated": truncated}
