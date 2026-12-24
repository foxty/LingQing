"""Unified Slack inbound extract (pure) and preprocess (async enrich) before chat."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from apps.tenant_app_service.agent_ingress.slack.client import SlackClientPort
from apps.tenant_app_service.agent_ingress.slack.inbound_message_context import assemble_slack_inbound_message
from apps.tenant_app_service.agent_ingress.slack.slack_inbound_canvas import collect_canvas_file_ids
from apps.tenant_app_service.agent_ingress.slack.slack_inbound_media import (
    SlackInboundMediaRef,
    collect_slack_media_refs,
)

if TYPE_CHECKING:
    from apps.tenant_app_service.agent_ingress.slack.domain import SlackMessageEvent


@dataclass(frozen=True)
class SlackInboundExtract:
    """Agent-visible text and enrichable refs from a raw Slack message event (no I/O)."""

    content: str
    incomplete_forward_context: bool
    canvas_file_ids: tuple[str, ...]
    media_refs: tuple[SlackInboundMediaRef, ...]


@dataclass(frozen=True)
class SlackInboundPreprocessResult:
    """Final human message string and enricher status flags for ingress notices."""

    message_text: str
    canvas_incomplete: bool


def extract_slack_inbound_from_payload(
    event: dict[str, Any],
    *,
    bot_user_id: str | None = None,
) -> SlackInboundExtract:
    """Single pure entry for text, canvas IDs, and registered media refs."""
    if not isinstance(event, dict):
        return SlackInboundExtract(
            content="",
            incomplete_forward_context=False,
            canvas_file_ids=(),
            media_refs=(),
        )
    assembled = assemble_slack_inbound_message(event, bot_user_id=bot_user_id)
    return SlackInboundExtract(
        content=assembled.content,
        incomplete_forward_context=assembled.incomplete_context,
        canvas_file_ids=tuple(collect_canvas_file_ids(event)),
        media_refs=collect_slack_media_refs(event, bot_user_id=bot_user_id),
    )


def slack_extract_is_processable(extract: SlackInboundExtract) -> bool:
    """True when extract carries text or an attachment eligible for enrichment."""
    return bool(extract.content.strip() or extract.canvas_file_ids or extract.media_refs)


async def preprocess_slack_inbound_for_chat(
    event: SlackMessageEvent,
    *,
    client: SlackClientPort,
    bot_token: str,
) -> SlackInboundPreprocessResult:
    """Apply mention stripping and async text enrichers before file admission."""
    from apps.tenant_app_service.agent_ingress.slack.domain import strip_bot_mention
    from apps.tenant_app_service.agent_ingress.slack.slack_inbound_canvas import (
        enrich_inbound_message_with_canvas,
    )

    message_text = strip_bot_mention(event.text, event.bot_user_id) if event.source == "app_mention" else event.text
    canvas_enriched = await enrich_inbound_message_with_canvas(
        message_text,
        event.canvas_file_ids,
        client=client,
        bot_token=bot_token,
        bot_user_id=event.bot_user_id,
    )
    return SlackInboundPreprocessResult(
        message_text=canvas_enriched.text,
        canvas_incomplete=canvas_enriched.incomplete,
    )
