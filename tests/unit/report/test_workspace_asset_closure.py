"""Unit tests for workspace report static asset closure."""

from __future__ import annotations

from pathlib import Path

import pytest

from apps.shared.common.exceptions import ValidationError
from apps.shared.report.workspace import build_workspace_report_metadata
from apps.shared.report.workspace_asset_closure import (
    authorize_workspace_report_asset,
    compute_published_workspace_assets,
    resolve_workspace_relative_ref,
)


def test_resolve_workspace_relative_ref_parent_assets() -> None:
    resolved = resolve_workspace_relative_ref(
        from_workspace_path="threads/phase1-kickoff/index.html",
        ref="../../assets/runtime.js",
    )
    assert resolved == "assets/runtime.js"


def test_resolve_workspace_relative_ref_skips_external() -> None:
    assert resolve_workspace_relative_ref(from_workspace_path="a/index.html", ref="https://cdn/x.js") is None


def test_compute_closure_includes_referenced_parent_file(tmp_path: Path) -> None:
    root = tmp_path / "ws"
    (root / "assets").mkdir(parents=True)
    (root / "threads" / "phase1-kickoff").mkdir(parents=True)
    (root / "assets" / "runtime.js").write_text("window.RUN = 1;", encoding="utf-8")
    (root / "threads" / "phase1-kickoff" / "index.html").write_text(
        '<html><script src="../../assets/runtime.js"></script></html>',
        encoding="utf-8",
    )

    def read_file_bytes(path: str) -> bytes:
        target = root / path
        if not target.is_file():
            raise ValidationError(f"missing {path}")
        return target.read_bytes()

    assets = compute_published_workspace_assets(
        entry_path="threads/phase1-kickoff/index.html",
        read_file_bytes=read_file_bytes,
    )
    assert "threads/phase1-kickoff/index.html" in assets
    assert "assets/runtime.js" in assets


def test_authorize_full_path_and_legacy_basename() -> None:
    meta = build_workspace_report_metadata(entry_path="threads/phase1-kickoff/index.html")
    meta["published_assets"] = [
        "threads/phase1-kickoff/index.html",
        "assets/runtime.js",
    ]

    def read_file_bytes(path: str) -> bytes:
        return b"x"

    assert (
        authorize_workspace_report_asset(
            report_metadata=meta,
            asset_path="assets/runtime.js",
            read_file_bytes=read_file_bytes,
        )
        == "assets/runtime.js"
    )
    assert (
        authorize_workspace_report_asset(
            report_metadata=meta,
            asset_path="index.html",
            read_file_bytes=read_file_bytes,
        )
        == "threads/phase1-kickoff/index.html"
    )


def test_allowlist_computed_when_metadata_missing_published_assets() -> None:
    meta = build_workspace_report_metadata(entry_path="threads/phase1-kickoff/index.html")

    def read_file_bytes(path: str) -> bytes:
        if path == "threads/phase1-kickoff/index.html":
            return b'<script src="../../assets/runtime.js"></script>'
        if path == "assets/runtime.js":
            return b"// ok"
        raise ValidationError(path)

    allowed_path = authorize_workspace_report_asset(
        report_metadata=meta,
        asset_path="assets/runtime.js",
        read_file_bytes=read_file_bytes,
    )
    assert allowed_path == "assets/runtime.js"


def test_authorize_rejects_path_outside_closure() -> None:
    meta = build_workspace_report_metadata(entry_path="deck/index.html")
    meta["published_assets"] = ["deck/index.html", "deck/deck.js"]

    def read_file_bytes(path: str) -> bytes:
        return b"x"

    with pytest.raises(ValidationError) as exc:
        authorize_workspace_report_asset(
            report_metadata=meta,
            asset_path="other/unpublished.js",
            read_file_bytes=read_file_bytes,
        )
    assert exc.value.details.get("code") == "REPORT_WORKSPACE_ASSET_FORBIDDEN"