"""Unit tests for Slack Canvas detection and ingress enrichment."""

import pytest

from apps.tenant_app_service.agent_ingress.slack.domain import parse_message_event
from apps.tenant_app_service.agent_ingress.slack.inbound_message_context import slack_inbound_has_processable_content
from apps.tenant_app_service.agent_ingress.slack.slack_inbound_canvas import (
    collect_canvas_file_ids,
    collect_canvas_file_ids_from_text,
    enrich_inbound_message_with_canvas,
)
from apps.tenant_app_service.agent_ingress.slack.slack_inbound_preprocess import (
    extract_slack_inbound_from_payload,
    slack_extract_is_processable,
)


def test_collect_canvas_id_from_forwarded_attachment_text():
    """Forwarded shares often paste only the file id and a read prompt."""
    event = {
        "type": "message",
        "text": "please retry",
        "attachments": [
            {
                "text": "F0FORWARD1 can you read this?",
                "author_name": "U0BAVFZECCA",
            }
        ],
    }
    assert collect_canvas_file_ids(event) == ["F0FORWARD1"]


def test_collect_canvas_id_from_assembled_forward_body():
    assembled = """please retry

[Forwarded message]
Author: Isaac Tian (U0BAVFZECCA)
---
F0FORWARD1 can you read this?"""
    assert collect_canvas_file_ids_from_text(assembled) == ["F0FORWARD1"]


def test_collect_canvas_id_from_share_line():
    event = {
        "type": "message",
        "text": "Shared this canvas: F0CANVAS99AB",
        "files": [],
    }
    assert collect_canvas_file_ids(event) == ["F0CANVAS99AB"]


def test_collect_canvas_id_from_quip_file_object():
    event = {
        "type": "message",
        "text": "",
        "files": [{"id": "F0QUIP123", "filetype": "quip", "pretty_type": "Canvas"}],
    }
    assert collect_canvas_file_ids(event) == ["F0QUIP123"]
    assert slack_inbound_has_processable_content(event) is True


def test_canvas_only_dm_parses_for_ingress():
    event = {
        "type": "message",
        "channel": "D123",
        "user": "U123",
        "text": "Shared this canvas: FONLY1234",
        "ts": "1.0",
        "channel_type": "im",
    }
    extracted = extract_slack_inbound_from_payload(event)
    assert slack_extract_is_processable(extracted)
    parsed = parse_message_event(event, event_id="EvCanvas")
    assert parsed is not None
    assert parsed.canvas_file_ids == ("FONLY1234",)


@pytest.mark.asyncio
async def test_enrich_appends_canvas_markdown():
    class _Client:
        async def get_canvas_markdown(
            self,
            *,
            bot_token: str,
            canvas_id: str,
            bot_user_id: str | None = None,
        ) -> str | None:
            assert bot_token == "xoxb-test"
            if canvas_id == "F0CANVAS99AB":
                return "# Title\n\nBody paragraph"
            return None

    result = await enrich_inbound_message_with_canvas(
        "please review",
        ("F0CANVAS99AB",),
        client=_Client(),
        bot_token="xoxb-test",
    )
    assert "please review" in result.text
    assert "[Canvas F0CANVAS99AB]" in result.text
    assert "Body paragraph" in result.text
    assert result.incomplete is False


@pytest.mark.asyncio
async def test_enrich_resolves_ids_from_message_text_when_event_empty():
    class _Client:
        async def get_canvas_markdown(
            self,
            *,
            bot_token: str,
            canvas_id: str,
            bot_user_id: str | None = None,
        ) -> str | None:
            if canvas_id == "F0FROMTEXT":
                return "Canvas body"
            return None

    forward_body = "please retry\n\n---\nF0FROMTEXT can you read this?"
    result = await enrich_inbound_message_with_canvas(
        forward_body,
        (),
        client=_Client(),
        bot_token="xoxb-test",
    )
    assert "[Canvas F0FROMTEXT]" in result.text
    assert "Canvas body" in result.text


@pytest.mark.asyncio
async def test_enrich_marks_incomplete_when_fetch_fails():
    class _Client:
        async def get_canvas_markdown(
            self,
            *,
            bot_token: str,
            canvas_id: str,
            bot_user_id: str | None = None,
        ) -> str | None:
            return None

    result = await enrich_inbound_message_with_canvas(
        "Shared this canvas: FMISSING",
        ("FMISSING",),
        client=_Client(),
        bot_token="xoxb-test",
    )
    assert result.incomplete is True
