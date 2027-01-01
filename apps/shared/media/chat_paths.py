"""Canonical object keys for chat-thread media originals (media scope)."""

from __future__ import annotations

import re

from apps.shared.common.object_key_layout import SCOPE_MEDIA, TENANTS_SEGMENT, parse_tenant_id_from_token
from apps.shared.media_processing.validation import normalize_media_id, original_object_key, validate_thread_id

_CHAT_ORIGINAL_SUFFIX = re.compile(
    rf"^/{SCOPE_MEDIA}/chat/threads/(?P<thread_id>[A-Za-z0-9_-]{{1,255}})/"
    rf"(?P<media_id>[0-9a-f]{{8}}-[0-9a-f]{{4}}-[0-9a-f]{{4}}-[0-9a-f]{{4}}-[0-9a-f]{{12}})/original(?P<ext>\.[^/]+)?$",
    re.IGNORECASE,
)


def chat_media_file_ref(*, tenant_id: int, thread_id: str, media_id: str, filename: str) -> str:
    """Full logical object key for a pinned chat original (matches ``MediaAsset.storage_ref``)."""
    return original_object_key(tenant_id, thread_id, media_id, filename)


def parse_chat_media_object_key(key: str) -> tuple[int, str, str] | None:
    """Return ``(tenant_id, thread_id, media_id)`` when ``key`` is a chat media original object key."""
    normalized = (key or "").strip().replace("\\", "/").strip("/")
    parts = [part for part in normalized.split("/") if part]
    if len(parts) < 6 or parts[0] != TENANTS_SEGMENT:
        return None
    tenant_id = parse_tenant_id_from_token(parts[1])
    if tenant_id is None:
        return None
    rel = "/" + "/".join(parts[2:])
    match = _CHAT_ORIGINAL_SUFFIX.match(rel)
    if match is None:
        return None
    thread_id = match.group("thread_id")
    try:
        media_id = normalize_media_id(match.group("media_id"))
    except Exception:
        return None
    try:
        validate_thread_id(thread_id)
    except Exception:
        return None
    return tenant_id, thread_id, media_id
