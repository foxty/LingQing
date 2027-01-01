"""Attachment manifest text and ingress metadata parsing (shared by chat + agents)."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Literal
from uuid import UUID

MediaManifestKind = Literal["image", "file", "audio"]

MEDIA_MANIFEST_HEADER = (
    "Attachments on this human message (use enabled parse tools with file_ref only; "
    "if truncated, page with offset—do not re-read via workspace or bash):"
)

_MIME_TYPE = re.compile(r"[a-z0-9][a-z0-9.+-]{0,63}/[a-z0-9][a-z0-9.+-]{0,127}", re.ASCII)


@dataclass(frozen=True, slots=True)
class MediaManifestEntry:
    media_id: UUID
    file_ref: str
    filename: str
    mime_type: str
    kind: MediaManifestKind


def ready_media_from_message_metadata(metadata: dict | None) -> list[MediaManifestEntry]:
    """Ready media handles from persisted human ``message_metadata.content_parts``."""
    parts = (metadata or {}).get("content_parts") or []
    ready: list[MediaManifestEntry] = []
    for raw in parts:
        if not isinstance(raw, dict):
            continue
        kind = raw.get("type")
        if kind not in ("image", "file", "audio"):
            continue
        if raw.get("status") != "ready" or raw.get("media_id") is None:
            continue
        try:
            media_id = UUID(str(raw["media_id"]))
        except (ValueError, AttributeError, TypeError):
            continue
        filename = str(raw.get("filename") or "attachment")
        mime_type = str(raw.get("mime_type") or "application/octet-stream")
        # file_ref is filled when tenant/thread context is known (agent ingress adapter).
        ready.append(
            MediaManifestEntry(
                media_id=media_id,
                file_ref="",
                filename=filename,
                mime_type=mime_type,
                kind=kind,
            )
        )
    return ready


def sanitize_manifest_filename(filename: str) -> str:
    name = re.split(r"[/\\]", filename)[-1]
    return "".join(char for char in name if char.isprintable() and char not in ":")[:255] or "attachment"


def build_media_manifest_content(media: list[MediaManifestEntry]) -> str | None:
    if not media:
        return None
    lines = [MEDIA_MANIFEST_HEADER]
    for part in media:
        mime_type = part.mime_type if _MIME_TYPE.fullmatch(part.mime_type) else "application/octet-stream"
        filename = sanitize_manifest_filename(part.filename)
        if not part.file_ref:
            continue
        lines.append(f"- file_ref={part.file_ref} filename={filename} type={part.kind} mime={mime_type}")
    if len(lines) <= 1:
        return None
    return "\n".join(lines)


def enrich_manifest_file_refs(
    entries: list[MediaManifestEntry],
    *,
    tenant_id: int,
    thread_id: str,
) -> list[MediaManifestEntry]:
    from apps.shared.media.chat_paths import chat_media_file_ref

    enriched: list[MediaManifestEntry] = []
    for entry in entries:
        if entry.file_ref:
            enriched.append(entry)
            continue
        enriched.append(
            MediaManifestEntry(
                media_id=entry.media_id,
                file_ref=chat_media_file_ref(
                    tenant_id=tenant_id,
                    thread_id=thread_id,
                    media_id=str(entry.media_id),
                    filename=entry.filename,
                ),
                filename=entry.filename,
                mime_type=entry.mime_type,
                kind=entry.kind,
            )
        )
    return enriched


def manifest_entry_from_ids(
    *,
    tenant_id: int,
    thread_id: str,
    media_id: UUID,
    filename: str,
    mime_type: str,
    kind: MediaManifestKind,
) -> MediaManifestEntry:
    from apps.shared.media.chat_paths import chat_media_file_ref

    return MediaManifestEntry(
        media_id=media_id,
        file_ref=chat_media_file_ref(
            tenant_id=tenant_id,
            thread_id=thread_id,
            media_id=str(media_id),
            filename=filename,
        ),
        filename=filename,
        mime_type=mime_type,
        kind=kind,
    )
