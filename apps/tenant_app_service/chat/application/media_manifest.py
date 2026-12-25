"""Chat adapters for shared attachment manifest helpers."""

from __future__ import annotations

from apps.shared.media_processing.chat_manifest import (
    MEDIA_MANIFEST_HEADER,
    MediaManifestEntry,
    enrich_manifest_file_refs,
    sanitize_manifest_filename,
)
from apps.shared.media_processing.chat_manifest import (
    build_media_manifest_content as _build_content,
)
from apps.tenant_app_service.chat.dtos.content_parts import MediaPart, stored_content_parts

__all__ = [
    "MEDIA_MANIFEST_HEADER",
    "MediaManifestEntry",
    "build_media_manifest_content",
    "media_parts_from_message_metadata",
    "sanitize_manifest_filename",
]


def media_parts_from_message_metadata(metadata: dict | None) -> list[MediaPart]:
    parts = stored_content_parts(metadata) or []
    return [
        part for part in parts if isinstance(part, MediaPart) and part.status == "ready" and part.media_id is not None
    ]


def build_media_manifest_content(
    media: list[MediaPart] | list[MediaManifestEntry],
    *,
    tenant_id: int,
    thread_id: str,
) -> str | None:
    if not media:
        return None
    if isinstance(media[0], MediaPart):
        entries = [
            MediaManifestEntry(
                media_id=part.media_id,
                file_ref="",
                filename=part.filename,
                mime_type=part.mime_type,
                kind=part.type,
            )
            for part in media
            if isinstance(part, MediaPart) and part.media_id is not None
        ]
        return _build_content(enrich_manifest_file_refs(entries, tenant_id=tenant_id, thread_id=thread_id))
    return _build_content(media)
