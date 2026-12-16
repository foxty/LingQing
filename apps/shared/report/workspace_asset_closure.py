"""Static asset closure for workspace-backed HTML reports."""

from __future__ import annotations

import re
from collections.abc import Callable
from pathlib import PurePosixPath

from apps.shared.common.exceptions import ValidationError
from apps.shared.report.workspace import (
    REPORT_METADATA_PUBLISHED_ASSETS,
    parse_workspace_report_metadata,
    resolve_path_under_base,
)
from apps.shared.user_workspace.domain import (
    ALLOWED_WORKSPACE_PREVIEW_SUFFIXES,
    normalize_workspace_relative_path,
)

_MAX_CLOSURE_FILES = 256
_MAX_FILE_BYTES = 5_242_880

_HTML_SRC_RE = re.compile(
    r"""<(?:script|img|source|video|audio|embed)\b[^>]*\bsrc\s*=\s*["']([^"']+)["']""",
    re.IGNORECASE,
)
_HTML_STYLESHEET_HREF_RE = re.compile(
    r"""<link\b[^>]*\brel\s*=\s*["']stylesheet["'][^>]*\bhref\s*=\s*["']([^"']+)["']""",
    re.IGNORECASE,
)
_HTML_HREF_STYLESHEET_RE = re.compile(
    r"""<link\b[^>]*\bhref\s*=\s*["']([^"']+)["'][^>]*\brel\s*=\s*["']stylesheet["']""",
    re.IGNORECASE,
)
_HTML_POSTER_RE = re.compile(
    r"""<video\b[^>]*\bposter\s*=\s*["']([^"']+)["']""",
    re.IGNORECASE,
)
_CSS_URL_RE = re.compile(r"""url\(\s*['"]?([^'")]+)['"]?\s*\)""", re.IGNORECASE)

_SKIP_REF_PREFIXES = ("http://", "https://", "//", "data:", "mailto:", "#", "javascript:")


def _normalize_asset_path(path: str) -> str:
    try:
        return normalize_workspace_relative_path(path)
    except ValueError as e:
        raise ValidationError(str(e)) from e


def resolve_workspace_relative_ref(*, from_workspace_path: str, ref: str) -> str | None:
    """Resolve ``ref`` relative to a workspace file path; skip externals and escapes."""
    cleaned = (ref or "").strip()
    if not cleaned:
        return None
    lower = cleaned.lower()
    if lower.startswith(_SKIP_REF_PREFIXES):
        return None
    if cleaned.startswith("/"):
        cleaned = cleaned.lstrip("/")

    base_dir = PurePosixPath(_normalize_asset_path(from_workspace_path)).parent
    raw = (base_dir / cleaned).as_posix()
    parts: list[str] = []
    for part in raw.split("/"):
        if part in ("", "."):
            continue
        if part == "..":
            if not parts:
                return None
            parts.pop()
            continue
        parts.append(part)
    if not parts:
        return None
    return "/".join(parts)


def _suffix_allowed(path: str) -> bool:
    suffix = PurePosixPath(path).suffix.lower()
    return suffix in ALLOWED_WORKSPACE_PREVIEW_SUFFIXES


def _extract_refs(content: bytes, *, workspace_path: str) -> set[str]:
    try:
        text = content.decode("utf-8")
    except UnicodeDecodeError:
        return set()

    patterns = (
        _HTML_SRC_RE,
        _HTML_STYLESHEET_HREF_RE,
        _HTML_HREF_STYLESHEET_RE,
        _HTML_POSTER_RE,
        _CSS_URL_RE,
    )
    found: set[str] = set()
    for pattern in patterns:
        for match in pattern.finditer(text):
            resolved = resolve_workspace_relative_ref(from_workspace_path=workspace_path, ref=match.group(1))
            if resolved:
                found.add(resolved)
    return found


def compute_published_workspace_assets(
    *,
    entry_path: str,
    read_file_bytes: Callable[[str], bytes],
    max_files: int = _MAX_CLOSURE_FILES,
) -> list[str]:
    """Collect workspace-relative paths reachable via static refs from the HTML entry."""
    entry = _normalize_asset_path(entry_path)
    queue: list[str] = [entry]
    seen: set[str] = set()
    ordered: list[str] = []

    while queue and len(ordered) < max_files:
        current = queue.pop(0)
        if current in seen:
            continue
        seen.add(current)
        if not _suffix_allowed(current):
            continue
        try:
            payload = read_file_bytes(current)
        except ValidationError:
            continue
        if len(payload) > _MAX_FILE_BYTES:
            raise ValidationError(
                "Workspace report asset exceeds size limit for publish.",
                details={"code": "REPORT_WORKSPACE_ASSET_TOO_LARGE", "path": current},
            )
        ordered.append(current)
        suffix = PurePosixPath(current).suffix.lower()
        if suffix in {".html", ".htm", ".css", ".js", ".mjs"}:
            for ref in _extract_refs(payload, workspace_path=current):
                if ref not in seen:
                    queue.append(ref)

    if entry not in ordered:
        try:
            read_file_bytes(entry)
        except ValidationError as e:
            raise ValidationError(
                "Workspace report entry is not readable.",
                details={"code": "REPORT_WORKSPACE_ENTRY_UNREADABLE", "path": entry},
            ) from e
        ordered.insert(0, entry)
    return ordered


def published_asset_allowlist(
    report_metadata: dict,
    *,
    read_file_bytes: Callable[[str], bytes],
) -> set[str]:
    """Return normalized workspace paths allowed for this published report."""
    raw = report_metadata.get(REPORT_METADATA_PUBLISHED_ASSETS)
    if isinstance(raw, list) and raw:
        return {_normalize_asset_path(item) for item in raw if isinstance(item, str) and item.strip()}
    entry_path, _base = parse_workspace_report_metadata(report_metadata)
    paths = compute_published_workspace_assets(entry_path=entry_path, read_file_bytes=read_file_bytes)
    return set(paths)


def authorize_workspace_report_asset(
    *,
    report_metadata: dict,
    asset_path: str,
    read_file_bytes: Callable[[str], bytes],
) -> str:
    """Map a URL asset segment to an allowed workspace path."""
    requested_raw = (asset_path or "").strip()
    if not requested_raw:
        raise ValidationError(
            "Report asset path is required.",
            details={"code": "REPORT_WORKSPACE_ASSET_INVALID"},
        )

    allowlist = published_asset_allowlist(report_metadata, read_file_bytes=read_file_bytes)
    entry_path, base_path = parse_workspace_report_metadata(report_metadata)

    candidates: list[str] = []
    try:
        candidates.append(_normalize_asset_path(requested_raw))
    except ValidationError:
        pass
    try:
        candidates.append(resolve_path_under_base(base_path=base_path, requested_path=requested_raw))
    except ValidationError:
        pass

    seen: set[str] = set()
    for candidate in candidates:
        if candidate in seen:
            continue
        seen.add(candidate)
        if candidate in allowlist:
            return candidate

    raise ValidationError(
        "Report asset is not part of this published workspace report.",
        details={"code": "REPORT_WORKSPACE_ASSET_FORBIDDEN", "path": requested_raw},
    )


__all__ = [
    "REPORT_METADATA_PUBLISHED_ASSETS",
    "authorize_workspace_report_asset",
    "compute_published_workspace_assets",
    "published_asset_allowlist",
    "resolve_workspace_relative_ref",
]
