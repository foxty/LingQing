"""Tests for shared path scope helpers."""

from __future__ import annotations

import pytest

from apps.shared.common.path_scope import normalize_relative_path_prefix


def test_normalize_relative_path_prefix_empty() -> None:
    assert normalize_relative_path_prefix("") == ""
    assert normalize_relative_path_prefix("  /  ") == ""


def test_normalize_relative_path_prefix_rejects_traversal() -> None:
    with pytest.raises(ValueError, match="stay within"):
        normalize_relative_path_prefix("../etc")