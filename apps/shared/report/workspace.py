"""Workspace-backed report path resolution and validation."""

from __future__ import annotations

from pathlib import PurePosixPath

from apps.shared.common.exceptions import ValidationError
from apps.shared.report.domain import (
    REPORT_METADATA_BASE_PATH,
    REPORT_METADATA_ENTRY_PATH,
    REPORT_METADATA_STORAGE,
    REPORT_STORAGE_WORKSPACE,
)
from apps.shared.user_workspace.domain import normalize_workspace_relative_path

REPORT_METADATA_ENTRY_ASSET_PATH = "entry_asset_path"


def _normalize_workspace_relative_path(path: str) -> str:
    try:
        return normalize_workspace_relative_path(path)
    except ValueError as e:
        raise ValidationError(str(e)) from e


def _normalize_dir_path(path: str) -> str:
    cleaned = (path or "").strip().replace("\\", "/").strip("/")
    if not cleaned:
        return ""
    parts = [part for part in cleaned.split("/") if part and part != "."]
    if ".." in parts:
        raise ValidationError("base_path must stay within the user workspace.")
    return "/".join(parts)


def _reject_hidden_path_segments(relative_path: str) -> None:
    for part in relative_path.split("/"):
        if part.startswith("."):
            raise ValidationError(
                "Path must not include hidden files or directories.",
                details={"code": "REPORT_WORKSPACE_HIDDEN_PATH", "path": relative_path},
            )


def workspace_base_path_from_entry(entry_path: str) -> str:
    """Directory containing the entry file (posix, no trailing slash)."""
    normalized = _normalize_workspace_relative_path(entry_path)
    parent = PurePosixPath(normalized).parent.as_posix()
    return parent if parent != "." else ""


def entry_asset_relative_path(entry_path: str, base_path: str) -> str:
    """Path of the entry file relative to ``base_path`` (for workspace asset URLs)."""
    entry = _normalize_workspace_relative_path(entry_path)
    base = _normalize_dir_path(base_path)
    if base and entry.startswith(f"{base}/"):
        return entry[len(base) + 1 :]
    return PurePosixPath(entry).name


def resolve_path_under_base(
    *,
    base_path: str,
    requested_path: str,
    entry_asset_path: str | None = None,
) -> str:
    """Resolve ``requested_path`` under ``base_path`` with traversal checks."""
    base = _normalize_dir_path(base_path)
    rel = _normalize_workspace_relative_path(requested_path)
    _reject_hidden_path_segments(rel)
    if not base:
        if entry_asset_path is not None:
            allowed = _normalize_workspace_relative_path(entry_asset_path)
            if rel != allowed:
                raise ValidationError(
                    "Legacy workspace-root reports may only serve the published entry file.",
                    details={"code": "REPORT_WORKSPACE_LEGACY_ROOT_ASSET_ONLY", "path": rel},
                )
    if base:
        combined = f"{base}/{rel}" if rel else base
    else:
        combined = rel
    resolved = "/".join(part for part in combined.split("/") if part and part != ".")
    if base and not (resolved == base or resolved.startswith(f"{base}/")):
        raise ValidationError(
            "Asset path must stay within the report workspace directory.",
            details={"code": "REPORT_WORKSPACE_ASSET_OUT_OF_SCOPE"},
        )
    _reject_hidden_path_segments(resolved)
    return resolved


def require_workspace_html_entry_path(entry_path: str) -> str:
    """Normalize and ensure publish entry is an HTML file under the workspace."""
    entry = _normalize_workspace_relative_path(entry_path)
    if not entry.lower().endswith(".html"):
        raise ValidationError(
            "Workspace report entry must be an .html file.",
            details={"code": "REPORT_WORKSPACE_ENTRY_NOT_HTML", "path": entry},
        )
    return entry


def require_workspace_report_entry_not_at_root(entry_path: str) -> str:
    """Ensure publish entry lives in a workspace subdirectory (not workspace root)."""
    entry = require_workspace_html_entry_path(entry_path)
    _reject_hidden_path_segments(entry)
    if not workspace_base_path_from_entry(entry):
        raise ValidationError(
            "Workspace report entry must be in a subdirectory, not the workspace root.",
            details={"code": "REPORT_WORKSPACE_ENTRY_AT_ROOT", "path": entry},
        )
    return entry


def build_workspace_report_metadata(
    *,
    entry_path: str,
    summary: str | None = None,
) -> dict:
    entry = require_workspace_report_entry_not_at_root(entry_path)
    base_path = workspace_base_path_from_entry(entry)
    meta: dict = {
        REPORT_METADATA_STORAGE: REPORT_STORAGE_WORKSPACE,
        REPORT_METADATA_ENTRY_PATH: entry,
        REPORT_METADATA_BASE_PATH: base_path,
        REPORT_METADATA_ENTRY_ASSET_PATH: entry_asset_relative_path(entry, base_path),
    }
    if summary:
        meta["summary"] = summary
    return meta


def is_workspace_entry_asset(*, report_metadata: dict | None, asset_path: str) -> bool:
    """True when ``asset_path`` is the published HTML entry for this workspace report."""
    meta = report_metadata or {}
    entry_asset = meta.get(REPORT_METADATA_ENTRY_ASSET_PATH)
    if isinstance(entry_asset, str) and entry_asset:
        try:
            return _normalize_workspace_relative_path(asset_path) == _normalize_workspace_relative_path(entry_asset)
        except ValidationError:
            return False
    try:
        entry_path, base_path = parse_workspace_report_metadata(report_metadata)
        expected = entry_asset_relative_path(entry_path, base_path)
        return _normalize_workspace_relative_path(asset_path) == expected
    except ValidationError:
        return False


def parse_workspace_report_metadata(report_metadata: dict | None) -> tuple[str, str]:
    """Return ``(entry_path, base_path)`` for a workspace-backed report."""
    meta = report_metadata or {}
    entry = meta.get(REPORT_METADATA_ENTRY_PATH)
    if not entry or not isinstance(entry, str):
        raise ValidationError(
            "Workspace report is missing entry_path in metadata.",
            details={"code": "REPORT_WORKSPACE_INVALID_METADATA"},
        )
    base = meta.get(REPORT_METADATA_BASE_PATH)
    if not base or not isinstance(base, str):
        base = workspace_base_path_from_entry(entry)
    return _normalize_workspace_relative_path(entry), _normalize_dir_path(base)
