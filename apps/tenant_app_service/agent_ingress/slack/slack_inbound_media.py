"""Extract registered Slack attachment IDs without retaining event-supplied URLs."""

from __future__ import annotations

import enum
import re
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from apps.tenant_app_service.agent_ingress.slack.slack_inbound_canvas import slack_file_is_canvas

_FILE_ID = re.compile(r"F[A-Z0-9]{1,63}")
_AUDIO_FILETYPES = frozenset({"mp3", "wav", "m4a", "mp4", "webm", "ogg", "oga", "flac", "aac"})
_AUDIO_MIME_ALIASES = {
    "video/mp4": "audio/mp4",
    "video/webm": "audio/webm",
    "application/ogg": "audio/ogg",
}


class SlackInboundMediaKind(enum.StrEnum):
    """Best-effort type for a media part whose import fails."""

    FILE = "file"
    IMAGE = "image"
    AUDIO = "audio"


@dataclass(frozen=True)
class SlackInboundMediaRef:
    """A registered Slack file; event metadata is only used for failure display."""

    kind: SlackInboundMediaKind
    slack_file_id: str
    filename: str | None = None
    mime_type: str | None = None


def is_slack_file_id(value: object) -> bool:
    return isinstance(value, str) and _FILE_ID.fullmatch(value) is not None


def collect_slack_media_refs(
    event: dict[str, Any], *, bot_user_id: str | None = None
) -> tuple[SlackInboundMediaRef, ...]:
    """Collect non-canvas Slack files in event order, once per Slack file ID."""
    if not isinstance(event, dict):
        return ()
    seen: set[str] = set()
    ordered: list[SlackInboundMediaRef] = []

    def add(ref: SlackInboundMediaRef) -> None:
        if ref.slack_file_id in seen:
            return
        seen.add(ref.slack_file_id)
        ordered.append(ref)

    _collect_files(event.get("files"), add)
    for attachment in _objects(event.get("attachments")):
        if bot_user_id and attachment.get("author_id") == bot_user_id:
            continue
        _collect_files(attachment.get("files"), add)
        for entry in _objects(attachment.get("message_blocks")):
            message = entry.get("message")
            if isinstance(message, dict):
                _collect_files(message.get("files"), add)
                _collect_from_blocks(message.get("blocks"), add)
        _collect_from_blocks(attachment.get("blocks"), add)

    _collect_from_blocks(event.get("blocks"), add)
    return tuple(ordered)


def _objects(value: Any) -> list[dict[str, Any]]:
    return [item for item in value if isinstance(item, dict)] if isinstance(value, list) else []


def _collect_files(files: Any, add: Callable[[SlackInboundMediaRef], None]) -> None:
    for file in _objects(files):
        file_id = file.get("id")
        if not is_slack_file_id(file_id) or slack_file_is_canvas(file):
            continue
        mime_type = _str_field(file.get("mimetype"))
        filename = _str_field(file.get("name")) or _str_field(file.get("title"))
        kind = _media_kind(file, mime_type=mime_type, filename=filename)
        add(
            SlackInboundMediaRef(
                kind=kind,
                slack_file_id=file_id,
                filename=filename,
                mime_type=mime_type,
            )
        )


def _collect_from_blocks(blocks: Any, add: Callable[[SlackInboundMediaRef], None]) -> None:
    for block in _objects(blocks):
        accessory = block.get("accessory")
        for node in (block, accessory):
            if not isinstance(node, dict) or node.get("type") != "image":
                continue
            file = node.get("slack_file")
            if isinstance(file, dict) and is_slack_file_id(file.get("id")):
                add(SlackInboundMediaRef(SlackInboundMediaKind.IMAGE, file["id"], _str_field(node.get("alt_text"))))


def slack_file_is_audio(file: dict[str, Any]) -> bool:
    """True for Slack audio clips and uploaded audio, including video/mp4 mislabels."""
    return (
        _media_kind(
            file,
            mime_type=_str_field(file.get("mimetype")),
            filename=_str_field(file.get("name")) or _str_field(file.get("title")),
        )
        is SlackInboundMediaKind.AUDIO
    )


def normalize_slack_audio_download(
    *,
    filename: str,
    mime_type: str | None,
    file: dict[str, Any] | None = None,
) -> tuple[str, str | None]:
    """Rewrite Slack clip names and mislabeled MIME types onto the chat audio allowlist."""
    meta = file or {}
    if not slack_file_is_audio({**meta, "name": filename, "mimetype": mime_type or meta.get("mimetype")}):
        return filename, mime_type
    normalized_mime = _AUDIO_MIME_ALIASES.get((mime_type or "").lower(), mime_type)
    suffix = filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
    if suffix in _AUDIO_FILETYPES:
        return filename, normalized_mime
    filetype = (_str_field(meta.get("filetype")) or "").lower()
    extension = filetype if filetype in _AUDIO_FILETYPES else "mp4"
    stem = filename.rsplit(".", 1)[0] if "." in filename else filename
    return f"{stem or 'audio_message'}.{extension}", normalized_mime or "audio/mp4"


def _media_kind(file: dict[str, Any], *, mime_type: str | None, filename: str | None) -> SlackInboundMediaKind:
    mime = (mime_type or "").lower()
    prefix = mime.split("/", 1)[0]
    if prefix in {"image", "audio"}:
        return SlackInboundMediaKind(prefix)
    subtype = (_str_field(file.get("subtype")) or "").lower()
    name = (filename or "").lower()
    if subtype == "slack_audio" or name.startswith("audio_message"):
        return SlackInboundMediaKind.AUDIO
    return SlackInboundMediaKind.FILE


def _str_field(value: Any) -> str | None:
    if isinstance(value, str):
        stripped = value.strip()
        return stripped or None
    return None
