"""Extract registered Slack attachment IDs without retaining event-supplied URLs."""

from __future__ import annotations

import enum
import re
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from apps.tenant_app_service.agent_ingress.slack.slack_inbound_canvas import slack_file_is_canvas

_FILE_ID = re.compile(r"F[A-Z0-9]{1,63}")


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
        prefix = (mime_type or "").lower().split("/", 1)[0]
        kind = SlackInboundMediaKind(prefix) if prefix in {"image", "audio"} else SlackInboundMediaKind.FILE
        add(
            SlackInboundMediaRef(
                kind=kind,
                slack_file_id=file_id,
                filename=_str_field(file.get("name")) or _str_field(file.get("title")),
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


def _str_field(value: Any) -> str | None:
    if isinstance(value, str):
        stripped = value.strip()
        return stripped or None
    return None
