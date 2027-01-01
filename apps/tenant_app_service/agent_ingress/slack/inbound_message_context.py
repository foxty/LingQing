"""Assemble Slack DM ingress text from user comments and forwarded/shared message payloads."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from apps.tenant_app_service.agent_ingress.slack.slack_inbound_block_text import (
    merge_slack_plain_and_blocks,
    text_from_slack_message_blocks,
)

_FORWARDED_HEADER = "[Forwarded message]"


@dataclass(frozen=True)
class SlackInboundAssembly:
    """Agent-visible input built from a Slack message event."""

    content: str
    incomplete_context: bool
    is_processable: bool


def slack_inbound_has_processable_content(event: dict[str, Any]) -> bool:
    """True when the event carries extractable content (see ``extract_slack_inbound_from_payload``)."""
    # Local import avoids preprocess ↔ assemble import cycle.
    from apps.tenant_app_service.agent_ingress.slack.slack_inbound_preprocess import (
        extract_slack_inbound_from_payload,
        slack_extract_is_processable,
    )

    return slack_extract_is_processable(extract_slack_inbound_from_payload(event))


def assemble_slack_inbound_message(
    event: dict[str, Any],
    *,
    bot_user_id: str | None = None,
) -> SlackInboundAssembly:
    """Build agent input from Slack message text plus forwarded attachment metadata."""
    if not isinstance(event, dict):
        return SlackInboundAssembly(content="", incomplete_context=False, is_processable=False)

    user_comment = merge_slack_plain_and_blocks(event)
    forward_sections: list[str] = []
    incomplete = False

    for attachment in _shared_attachments(event, bot_user_id=bot_user_id):
        section, section_incomplete = _format_forwarded_attachment(attachment)
        if section:
            forward_sections.append(section)
        incomplete = incomplete or section_incomplete

    if not user_comment and not forward_sections:
        return SlackInboundAssembly(content="", incomplete_context=incomplete, is_processable=False)

    parts: list[str] = []
    if user_comment:
        parts.append(user_comment)
    if forward_sections:
        parts.append("\n\n".join(forward_sections))

    content = "\n\n".join(parts).strip()
    return SlackInboundAssembly(
        content=content,
        incomplete_context=incomplete,
        is_processable=bool(content),
    )


def _shared_attachments(event: dict[str, Any], *, bot_user_id: str | None = None) -> list[dict[str, Any]]:
    attachments = event.get("attachments")
    if not isinstance(attachments, list):
        return []
    shared: list[dict[str, Any]] = []
    for attachment in attachments:
        if not isinstance(attachment, dict):
            continue
        if not _is_forwarded_attachment(attachment):
            continue
        author_id = attachment.get("author_id")
        if bot_user_id and author_id == bot_user_id:
            continue
        shared.append(attachment)
    return shared


def _is_forwarded_attachment(attachment: dict[str, Any]) -> bool:
    """Distinguish Slack message shares from generic link previews."""
    if attachment.get("is_share") is True:
        return True
    if attachment.get("is_reply_unfurl") is True:
        return True
    if attachment.get("is_msg_unfurl") is True:
        if attachment.get("message_blocks") or attachment.get("channel_id") or attachment.get("author_id"):
            return True
    if attachment.get("message_blocks"):
        return True
    # Plain URL previews are not forwarded chat content.
    if attachment.get("original_url") and not attachment.get("from_url"):
        return False
    return False


def _format_forwarded_attachment(attachment: dict[str, Any]) -> tuple[str, bool]:
    body, body_degraded = _attachment_body(attachment)
    metadata_lines = _attachment_metadata_lines(attachment)
    metadata_incomplete = _attachment_metadata_incomplete(attachment, metadata_lines)

    lines = [_FORWARDED_HEADER, *metadata_lines]
    incomplete = body_degraded or metadata_incomplete

    if body:
        lines.append("---")
        lines.append(body)
    elif _attachment_has_attachment_clues(attachment):
        # A placeholder is not a user prompt. The attachment import determines
        # whether a file-only forward has any usable turn input.
        return "", True
    else:
        incomplete = True

    section = "\n".join(lines).strip()
    return section, incomplete


def _attachment_metadata_lines(attachment: dict[str, Any]) -> list[str]:
    lines: list[str] = []
    author = attachment.get("author_name") or attachment.get("author_subname")
    author_id = attachment.get("author_id")
    if author:
        lines.append(f"Author: {author}" + (f" ({author_id})" if author_id else ""))
    elif author_id:
        lines.append(f"Author: {author_id}")

    channel_id = attachment.get("channel_id")
    if channel_id:
        lines.append(f"Source channel: {channel_id}")

    channel_team = attachment.get("channel_team")
    if channel_team:
        lines.append(f"Source workspace: {channel_team}")

    ts = attachment.get("ts")
    if ts:
        lines.append(f"Timestamp: {ts}")

    from_url = attachment.get("from_url")
    if from_url:
        lines.append(f"Permalink: {from_url}")

    footer = attachment.get("footer")
    if footer:
        lines.append(f"Context: {footer}")

    return lines


def _attachment_metadata_incomplete(attachment: dict[str, Any], metadata_lines: list[str]) -> bool:
    if not metadata_lines:
        return True
    has_author = bool(attachment.get("author_name") or attachment.get("author_subname") or attachment.get("author_id"))
    has_source = bool(attachment.get("channel_id") or attachment.get("from_url"))
    has_time = bool(attachment.get("ts"))
    return not has_author and not has_source and not has_time


def _attachment_body(attachment: dict[str, Any]) -> tuple[str, bool]:
    """Prefer structured ``message_blocks`` / ``blocks`` over shallow attachment ``text``."""
    from_messages = text_from_slack_message_blocks(attachment.get("message_blocks"))
    if from_messages:
        return from_messages, False

    merged = merge_slack_plain_and_blocks(attachment)
    if merged:
        return merged, False

    if _attachment_has_attachment_clues(attachment):
        return "", False

    fallback = (attachment.get("fallback") or "").strip()
    if fallback:
        return fallback, True

    title = (attachment.get("title") or "").strip()
    if title:
        return title, True

    return "", False


def _attachment_has_attachment_clues(attachment: dict[str, Any]) -> bool:
    files = attachment.get("files")
    if isinstance(files, list) and files:
        return True
    if attachment.get("image_url") or attachment.get("thumb_url"):
        return True
    return _message_blocks_have_attachment_clues(attachment.get("message_blocks"))


def _message_blocks_have_attachment_clues(message_blocks: Any) -> bool:
    if not isinstance(message_blocks, list):
        return False
    for entry in message_blocks:
        if not isinstance(entry, dict):
            continue
        message = entry.get("message")
        if not isinstance(message, dict):
            continue
        nested_files = message.get("files")
        if isinstance(nested_files, list) and nested_files:
            return True
        blocks = message.get("blocks")
        if not isinstance(blocks, list):
            continue
        for block in blocks:
            if not isinstance(block, dict):
                continue
            if block.get("type") in {"image", "file"}:
                return True
    return False
