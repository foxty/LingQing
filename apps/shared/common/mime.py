"""MIME type helpers for static file responses."""

from __future__ import annotations

import mimetypes


def guess_media_type(path: str) -> str:
    guessed, _ = mimetypes.guess_type(path)
    return guessed or "application/octet-stream"
