"""Workspace relative path glob matching (domain policy)."""

from __future__ import annotations

from apps.shared.user_workspace.domain import relative_path_matches_glob


def test_relative_path_matches_glob_patterns() -> None:
    path = "threads/sales-deck/index.html"
    assert relative_path_matches_glob(path, "*.html")
    assert relative_path_matches_glob(path, "sales-deck")
    assert relative_path_matches_glob(path, "*deck*")
    assert not relative_path_matches_glob(path, "asdfa")
    assert relative_path_matches_glob("notes/readme.md", "*.md")
