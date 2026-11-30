"""Slack Canvas references on inbound events → markdown for the agent."""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from apps.shared.infra.logging.logger import get_logger
from apps.tenant_app_service.agent_ingress.slack.client import SlackClientPort

logger = get_logger(__name__)

_CANVAS_SHARE_PATTERN = re.compile(r"(?i)shared this canvas:\s*(F[A-Z0-9]{8,})")
_READ_CANVAS_PROMPT_PATTERN = re.compile(
    r"(?i)\b(F[A-Z0-9]{8,})\b\s*(?:can you read|please read|read this|read\s*\?)"
)
_SLACK_FILE_ID_PATTERN = re.compile(r"\b(F[A-Z0-9]{8,})\b")
_CANVAS_HEADER = "[Canvas {canvas_id}]"
_DEFAULT_MAX_CHARS = 100_000


def _add_canvas_id(add, file_id: Any) -> None:
    if not isinstance(file_id, str) or not file_id.startswith("F"):
        return
    add(file_id)


def _collect_canvas_ids_from_text(text: str, add) -> None:
    if not isinstance(text, str) or not text.strip():
        return
    for match in _CANVAS_SHARE_PATTERN.finditer(text):
        _add_canvas_id(add, match.group(1))
    for match in _READ_CANVAS_PROMPT_PATTERN.finditer(text):
        _add_canvas_id(add, match.group(1))
    if re.search(r"(?i)canvas", text):
        for match in _SLACK_FILE_ID_PATTERN.finditer(text):
            _add_canvas_id(add, match.group(1))


def collect_canvas_file_ids_from_text(text: str) -> list[str]:
    """Collect canvas file ids embedded in assembled agent-visible text."""
    seen: set[str] = set()
    ordered: list[str] = []

    def add(file_id: str) -> None:
        if file_id in seen:
            return
        seen.add(file_id)
        ordered.append(file_id)

    _collect_canvas_ids_from_text(text, add)
    return ordered


def merge_canvas_file_ids(*groups: Sequence[str]) -> tuple[str, ...]:
    seen: set[str] = set()
    ordered: list[str] = []
    for group in groups:
        for file_id in group:
            if file_id in seen:
                continue
            seen.add(file_id)
            ordered.append(file_id)
    return tuple(ordered)


def collect_canvas_file_ids(event: dict[str, Any]) -> list[str]:
    """Collect Slack Canvas file ids referenced on a message event payload."""
    if not isinstance(event, dict):
        return []
    seen: set[str] = set()
    ordered: list[str] = []

    def add(file_id: Any) -> None:
        if not isinstance(file_id, str) or not file_id.startswith("F"):
            return
        if file_id in seen:
            return
        seen.add(file_id)
        ordered.append(file_id)

    text = event.get("text") or ""
    if isinstance(text, str):
        _collect_canvas_ids_from_text(text, add)

    for file_obj in event.get("files") or []:
        if isinstance(file_obj, dict) and slack_file_is_canvas(file_obj):
            add(file_obj.get("id"))

    for attachment in event.get("attachments") or []:
        if not isinstance(attachment, dict):
            continue
        for file_obj in attachment.get("files") or []:
            if isinstance(file_obj, dict) and slack_file_is_canvas(file_obj):
                add(file_obj.get("id"))
        for field in ("text", "fallback", "title"):
            field_text = attachment.get(field)
            if isinstance(field_text, str):
                _collect_canvas_ids_from_text(field_text, add)
        _collect_from_message_blocks(attachment.get("message_blocks"), add)

    _collect_from_blocks(event.get("blocks"), add)
    return ordered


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
            if isinstance(file_obj, dict) and slack_file_is_canvas(file_obj):
                add(file_obj.get("id"))
        plain = message.get("text")
        if isinstance(plain, str):
            _collect_canvas_ids_from_text(plain, add)
        _collect_from_blocks(message.get("blocks"), add)


def _collect_from_blocks(blocks: Any, add) -> None:
    if not isinstance(blocks, list):
        return
    for block in blocks:
        if not isinstance(block, dict):
            continue
        if block.get("type") == "file":
            add(block.get("external_id") or block.get("file_id"))
        if block.get("type") == "rich_text":
            for element in block.get("elements") or []:
                if isinstance(element, dict) and element.get("type") == "canvas_unfurl":
                    add(element.get("canvas_id") or element.get("file_id"))


def slack_file_is_canvas(file_obj: dict[str, Any]) -> bool:
    filetype = (file_obj.get("filetype") or "").lower()
    if filetype in {"quip", "canvas"}:
        return True
    pretty = (file_obj.get("pretty_type") or "").lower()
    if "canvas" in pretty:
        return True
    mimetype = (file_obj.get("mimetype") or "").lower()
    if "slack-docs" in mimetype:
        return True
    return False


@dataclass(frozen=True)
class CanvasEnrichmentResult:
    text: str
    incomplete: bool


async def enrich_inbound_message_with_canvas(
    message_text: str,
    canvas_file_ids: Sequence[str],
    *,
    client: SlackClientPort,
    bot_token: str,
    max_chars: int = _DEFAULT_MAX_CHARS,
    bot_user_id: str | None = None,
) -> CanvasEnrichmentResult:
    """Append fetched canvas markdown when the ingress event references canvas file ids."""
    base = (message_text or "").strip()
    merged_ids = merge_canvas_file_ids(canvas_file_ids, collect_canvas_file_ids_from_text(base))
    if not merged_ids:
        return CanvasEnrichmentResult(text=base, incomplete=False)

    sections: list[str] = []
    failures = 0
    for canvas_id in merged_ids:
        markdown = await _fetch_canvas_markdown(
            client,
            bot_token=bot_token,
            canvas_id=canvas_id,
            bot_user_id=bot_user_id,
        )
        if not markdown:
            failures += 1
            continue
        if len(markdown) > max_chars:
            markdown = markdown[: max_chars - 50].rstrip() + "\n\n… (canvas truncated)"
        sections.append(_CANVAS_HEADER.format(canvas_id=canvas_id) + "\n" + markdown.strip())

    if not sections:
        return CanvasEnrichmentResult(text=base, incomplete=failures > 0)

    canvas_blob = "\n\n".join(sections)
    if base:
        combined = f"{base}\n\n{canvas_blob}"
    else:
        combined = canvas_blob
    incomplete = failures > 0
    return CanvasEnrichmentResult(text=combined, incomplete=incomplete)


async def _fetch_canvas_markdown(
    client: SlackClientPort,
    *,
    bot_token: str,
    canvas_id: str,
    bot_user_id: str | None = None,
) -> str | None:
    try:
        return await client.get_canvas_markdown(
            bot_token=bot_token,
            canvas_id=canvas_id,
            bot_user_id=bot_user_id,
        )
    except Exception:
        logger.warning(
            "Slack get_canvas_markdown raised for canvas_id=%s",
            canvas_id,
            exc_info=True,
        )
        return None
