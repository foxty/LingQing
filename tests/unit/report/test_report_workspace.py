"""Unit tests for workspace-backed report path helpers."""

from __future__ import annotations

import pytest

from apps.shared.common.exceptions import ValidationError
from apps.shared.report.workspace import (
    build_workspace_report_metadata,
    entry_asset_relative_path,
    require_workspace_html_entry_path,
    resolve_path_under_base,
    workspace_base_path_from_entry,
)


def test_workspace_base_path_from_entry() -> None:
    assert workspace_base_path_from_entry("presentations/deck/index.html") == "presentations/deck"


def test_entry_asset_relative_path() -> None:
    assert (
        entry_asset_relative_path("presentations/deck/index.html", "presentations/deck") == "index.html"
    )


def test_resolve_path_under_base_blocks_traversal() -> None:
    with pytest.raises(ValidationError):
        resolve_path_under_base(base_path="presentations/deck", requested_path="../secrets.html")


def test_require_workspace_html_entry_path() -> None:
    assert require_workspace_html_entry_path("presentations/a/index.html") == "presentations/a/index.html"
    with pytest.raises(ValidationError):
        require_workspace_html_entry_path("presentations/readme.md")


def test_build_workspace_metadata_includes_entry_asset_path() -> None:
    meta = build_workspace_report_metadata(entry_path="presentations/deck/index.html")
    assert meta["entry_asset_path"] == "index.html"