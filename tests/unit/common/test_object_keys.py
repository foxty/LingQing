"""Object key relative segment normalization."""

from __future__ import annotations

import pytest

from apps.shared.common.object_keys import normalize_object_key_relative


def test_normalize_object_key_relative_rejects_traversal() -> None:
    with pytest.raises(ValueError, match="\\.\\."):
        normalize_object_key_relative("../secret.txt")


def test_normalize_object_key_relative_rejects_empty() -> None:
    with pytest.raises(ValueError, match="non-empty"):
        normalize_object_key_relative("   ")