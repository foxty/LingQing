"""Unit tests for unified Slack inbound extract and preprocess."""

import pytest

from apps.tenant_app_service.agent_ingress.slack.domain import parse_message_event, parse_slack_ingress_event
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
            {"id": "FIMG01", "mimetype": "image/png", "title": "chart.png"},
            {"id": "F_CANVAS", "filetype": "quip", "pretty_type": "Canvas"},
        ],
    }
    extracted = extract_slack_inbound_from_payload(event)
    assert extracted.content == "see file"
    assert slack_extract_is_processable(extracted)
    assert "F_CANVAS" in extracted.canvas_file_ids
    assert len(extracted.media_refs) == 1
    assert extracted.media_refs[0].slack_file_id == "FIMG01"
    assert extracted.media_refs[0].kind == SlackInboundMediaKind.IMAGE


def test_file_only_dm_is_processable():
    event = {
        "type": "message",
        "text": "",
        "files": [{"id": "FDOC01", "mimetype": "application/pdf", "title": "spec.pdf"}],
    }
    extracted = extract_slack_inbound_from_payload(event)
    assert slack_extract_is_processable(extracted)
    assert collect_slack_media_refs(event)[0].kind == SlackInboundMediaKind.FILE


def test_only_registered_ids_are_collected_and_deduped_in_event_order():
    event = {
        "files": [
            {"id": "FDOC01", "mimetype": "application/pdf", "url_private": "https://example.test/ignore"},
            {"id": "FVOICE", "mimetype": "audio/ogg"},
            {"id": "F/elsewhere", "mimetype": ["invalid"]},
        ],
        "attachments": [{"image_url": "https://example.test/ignore.png"}],
        "blocks": [
            {"type": "file", "source": "remote", "external_id": "FREMOTE"},
            {"type": "image", "image_url": "https://files.slack.com/unregistered.png"},
            {"type": "image", "slack_file": {"id": "FDOC01"}},
            {"type": "image", "slack_file": {"id": "FIMAGE"}},
        ],
    }
    refs = collect_slack_media_refs(event)
    assert [ref.slack_file_id for ref in refs] == ["FDOC01", "FVOICE", "FIMAGE"]
    assert [ref.kind for ref in refs] == [
        SlackInboundMediaKind.FILE,
        SlackInboundMediaKind.AUDIO,
        SlackInboundMediaKind.IMAGE,
    ]


def test_slack_audio_clip_mislabeled_as_video_is_classified_as_audio():
    event = {
        "files": [
            {
                "id": "FCLIP01",
                "name": "audio_message.mp4",
                "mimetype": "video/mp4",
                "subtype": "slack_audio",
                "filetype": "mp4",
            }
        ]
    }
    ref = collect_slack_media_refs(event)[0]
    assert ref.kind == SlackInboundMediaKind.AUDIO
    assert ref.filename == "audio_message.mp4"


@pytest.mark.parametrize("event_type", ["message", "app_mention"])
def test_channel_mention_preserves_files_when_caption_is_empty(event_type):
    event = {
        "type": event_type,
        "text": "<@UBOT>",
        "channel": "C1",
        "channel_type": "channel",
        "user": "U1",
        "ts": "1.0",
        "files": [{"id": "FIMAGE"}],
    }
    parsed = parse_slack_ingress_event(event, event_id="Ev1", bot_user_id="UBOT")
    assert parsed is not None
    assert [ref.slack_file_id for ref in parsed.media_refs] == ["FIMAGE"]
    if event_type == "message":
        assert parse_slack_ingress_event(event, event_id="Ev1", bot_user_id="UOTHER") is None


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
    assert result.canvas_incomplete is False
