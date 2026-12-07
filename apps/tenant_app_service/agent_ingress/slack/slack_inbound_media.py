"""Slack inbound file/image references (metadata only; fetch is a future enrich step)."""

from __future__ import annotations

import enum
from dataclasses import dataclass
from typing import Any

from apps.tenant_app_service.agent_ingress.slack.slack_inbound_canvas import slack_file_is_canvas


class SlackInboundMediaKind(enum.StrEnum):
    """Kinds of Slack media we may enrich before chat."""

    FILE = "file"
    IMAGE = "image"


@dataclass(frozen=True)
class SlackInboundMediaRef:
    """One Slack attachment reference collected at extract time (no bytes yet)."""

    kind: SlackInboundMediaKind
    slack_file_id: str | None = None
    image_url: str | None = None
    title: str | None = None


def collect_slack_media_refs(event: dict[str, Any]) -> tuple[SlackInboundMediaRef, ...]:
    """Collect non-canvas file/image refs from a message event (pure, no I/O)."""
    if not isinstance(event, dict):
        return ()
    seen: set[tuple[SlackInboundMediaKind, str]] = set()
    ordered: list[SlackInboundMediaRef] = []

    def add(ref: SlackInboundMediaRef) -> None:
        key = (ref.kind, ref.slack_file_id or ref.image_url or "")
        if not key[1] or key in seen:
            return
        seen.add(key)
        ordered.append(ref)

    for file_obj in event.get("files") or []:
        if isinstance(file_obj, dict):
            _add_file_obj(file_obj, add)

    for attachment in event.get("attachments") or []:
        if not isinstance(attachment, dict):
            continue
        for file_obj in attachment.get("files") or []:
            if isinstance(file_obj, dict):
                _add_file_obj(file_obj, add)
        image_url = attachment.get("image_url") or attachment.get("thumb_url")
        if isinstance(image_url, str) and image_url.strip():
            add(
                SlackInboundMediaRef(
                    kind=SlackInboundMediaKind.IMAGE,
                    image_url=image_url.strip(),
                    title=_str_field(attachment.get("title")),
                )
            )
        _collect_from_message_blocks(attachment.get("message_blocks"), add)

    _collect_from_blocks(event.get("blocks"), add)
    return tuple(ordered)


def _add_file_obj(file_obj: dict[str, Any], add) -> None:
    if slack_file_is_canvas(file_obj):
        return
    file_id = file_obj.get("id")
    if not isinstance(file_id, str) or not file_id.startswith("F"):
        return
    mimetype = (file_obj.get("mimetype") or "").lower()
    kind = SlackInboundMediaKind.IMAGE if mimetype.startswith("image/") else SlackInboundMediaKind.FILE
    add(
        SlackInboundMediaRef(
            kind=kind,
            slack_file_id=file_id,
            title=_str_field(file_obj.get("title") or file_obj.get("name")),
        )
    )


def _collect_from_message_blocks(message_blocks: Any, add) -> None:
    if not isinstance(message_blocks, list):
        return
    for entry in message_blocks:
        if not isinstance(entry, dict):
            continue
        message = entry.get("message")
        if not isinstance(message, dict):
            continue
        for file_obj in message.get("files") or []:
            if isinstance(file_obj, dict):
                _add_file_obj(file_obj, add)
        _collect_from_blocks(message.get("blocks"), add)


def _collect_from_blocks(blocks: Any, add) -> None:
    if not isinstance(blocks, list):
        return
    for block in blocks:
        if not isinstance(block, dict):
            continue
        block_type = block.get("type")
        if block_type == "image":
            image_url = block.get("image_url")
            if isinstance(image_url, str) and image_url.strip():
                add(
                    SlackInboundMediaRef(
                        kind=SlackInboundMediaKind.IMAGE,
                        image_url=image_url.strip(),
                        title=_str_field(block.get("alt_text")),
                    )
                )
        elif block_type == "file":
            file_id = block.get("external_id") or block.get("file_id")
            if isinstance(file_id, str) and file_id.startswith("F"):
                add(SlackInboundMediaRef(kind=SlackInboundMediaKind.FILE, slack_file_id=file_id))


def _str_field(value: Any) -> str | None:
    if isinstance(value, str):
        stripped = value.strip()
        return stripped or None
    return None
