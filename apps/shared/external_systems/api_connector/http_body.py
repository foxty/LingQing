"""Typed HTTP bodies returned by connector execution (before presentation serializers)."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class BinaryHttpBody:
    """Raw bytes from an operation whose response_schema declares binary / octet content."""

    content_type: str
    data: bytes
