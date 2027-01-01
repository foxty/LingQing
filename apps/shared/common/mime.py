"""MIME type helpers for static file responses and upload admission."""

from __future__ import annotations

import mimetypes

from apps.shared.common.http_utils import normalize_media_type

GENERIC_UPLOAD_MIME_TYPES = frozenset({"application/octet-stream", "binary/octet-stream"})


def guess_media_type(path: str) -> str:
    guessed, _ = mimetypes.guess_type(path)
    return guessed or "application/octet-stream"


def is_generic_upload_mime(content_type: str | None) -> bool:
    """True when the client did not declare a specific type (trust extension and magic bytes)."""
    if not (content_type or "").strip():
        return True
    return normalize_media_type(content_type) in GENERIC_UPLOAD_MIME_TYPES
