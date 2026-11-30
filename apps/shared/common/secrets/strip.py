"""Strip secret keys from JSON dicts before merge/overlay."""

from __future__ import annotations

from copy import deepcopy
from typing import Any


def strip_sensitive_fields(data: dict[str, Any], *, sensitive_keys: frozenset[str]) -> dict[str, Any]:
    """Remove top-level secret keys from a config dict (caller supplies key names from secret policies)."""
    cleaned = deepcopy(data)
    for key in list(cleaned.keys()):
        if key in sensitive_keys:
            del cleaned[key]
    return cleaned
