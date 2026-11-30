"""Unit tests for unified Slack inbound extract and preprocess."""

import pytest

from apps.tenant_app_service.agent_ingress.slack.domain import parse_message_event
from apps.tenant_app_service.agent_ingress.slack.slack_inbound_media import (
    SlackInboundMediaKind,
    collect_slack_media_refs,
)
from apps.tenant_app_service.agent_ingress.slack.slack_inbound_preprocess import (
    extract_slack_inbound_from_payload,
    preprocess_slack_inbound_for_chat,
    slack_extract_is_processable,
)


def test_extract_unifies_text_canvas_and_media_refs():
    event = {
        "type": "message",
        "text": "see file",
        "files": [
            {"id": "F_IMG01", "mimetype": "image/png", "title": "chart.png"},
            {"id": "F_CANVAS", "filetype": "quip", "pretty_type": "Canvas"},
        ],
    }
    extracted = extract_slack_inbound_from_payload(event)
    assert extracted.content == "see file"
    assert slack_extract_is_processable(extracted)
    assert "F_CANVAS" in extracted.canvas_file_ids
    assert len(extracted.media_refs) == 1
    assert extracted.media_refs[0].slack_file_id == "F_IMG01"
    assert extracted.media_refs[0].kind == SlackInboundMediaKind.IMAGE


def test_media_refs_collected_but_file_only_dm_not_processable_yet():
    """Refs are harvested for a future enrich step; ingress still ignores file-only DMs."""
    event = {
        "type": "message",
        "text": "",
        "files": [{"id": "F_DOC01", "mimetype": "application/pdf", "title": "spec.pdf"}],
    }
    extracted = extract_slack_inbound_from_payload(event)
    assert slack_extract_is_processable(extracted) is False
    assert collect_slack_media_refs(event)[0].kind == SlackInboundMediaKind.FILE


def test_quip_only_canvas_processable_via_extract_not_assemble():
    event = {
        "type": "message",
        "text": "",
        "files": [{"id": "F0QUIP_ONLY", "filetype": "quip", "pretty_type": "Canvas"}],
    }
    from apps.tenant_app_service.agent_ingress.slack.inbound_message_context import (
        assemble_slack_inbound_message,
    )

    assert assemble_slack_inbound_message(event).is_processable is False
    extracted = extract_slack_inbound_from_payload(event)
    assert slack_extract_is_processable(extracted)


def test_parse_message_event_uses_unified_extract():
    event = {
        "type": "message",
        "channel": "D1",
        "user": "U1",
        "text": "Shared this canvas: FONLY1234",
        "ts": "1.0",
        "channel_type": "im",
    }
    parsed = parse_message_event(event, event_id="Ev1")
    assert parsed is not None
    assert parsed.canvas_file_ids == ("FONLY1234",)
    assert parsed.media_refs == ()


@pytest.mark.asyncio
async def test_preprocess_runs_canvas_enricher():
    class _Client:
        async def get_canvas_markdown(
            self,
            *,
            bot_token: str,
            canvas_id: str,
            bot_user_id: str | None = None,
        ) -> str | None:
            if canvas_id == "F0X":
                return "body"
            return None

    from apps.tenant_app_service.agent_ingress.slack.domain import SlackMessageEvent

    event = SlackMessageEvent(
        event_id="E",
        team_id="T",
        user_id="U",
        channel_id="D",
        text="hi",
        ts="1",
        channel_type="im",
        canvas_file_ids=("F0X",),
    )
    result = await preprocess_slack_inbound_for_chat(event, client=_Client(), bot_token="xoxb")
    assert "[Canvas F0X]" in result.message_text
    assert "body" in result.message_text
    assert result.media_incomplete is False