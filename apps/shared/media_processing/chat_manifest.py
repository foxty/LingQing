"""Attachment manifest text and ingress metadata parsing (shared by chat + agents)."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Literal
from uuid import UUID

MediaManifestKind = Literal["image", "file", "audio"]

MEDIA_MANIFEST_HEADER = (
    "Attachments on this human message (use enabled attachment parse tools with media_id only; "
    "if truncated, page with offset—do not re-read via workspace or bash):"
)

_MIME_TYPE = re.compile(r"[a-z0-9][a-z0-9.+-]{0,63}/[a-z0-9][a-z0-9.+-]{0,127}", re.ASCII)


@dataclass(frozen=True, slots=True)
class MediaManifestEntry:
    media_id: UUID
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
        ready.append(
            MediaManifestEntry(
                media_id=media_id,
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
        lines.append(f"- media_id={part.media_id} filename={filename} type={part.kind} mime={mime_type}")
    return "\n".join(lines)
