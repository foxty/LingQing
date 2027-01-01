"""Verify Slack attachments persist and pin through the committed chat turn."""

import json
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from sqlalchemy import select

from apps.shared.infra.db import session as db_session
from apps.shared.infra.db.models import MediaAsset, ThreadMainMessage
from apps.shared.infra.storage.local_object_store import LocalObjectStore
from apps.shared.media_processing import service as media_service
from apps.tenant_app_service.agent_ingress.slack import ingress_service
from apps.tenant_app_service.agent_ingress.slack.chat_turn_flow import SlackCommittedChatTurnResult
from apps.tenant_app_service.agent_ingress.slack.client import file_download
from apps.tenant_app_service.agent_ingress.slack.domain import parse_message_event
from apps.tenant_app_service.agent_ingress.slack.repository import SlackRepository
from apps.tenant_app_service.chat.application import chat_attachments, prepare_chat_turn_committed
from tests.slack.slack_event_factory import make_message_event

pytestmark = pytest.mark.integration


@pytest.mark.asyncio
@pytest.mark.parametrize(("kind", "partial"), [("file", False), ("file", True), ("audio", False)])
async def test_dm_stores_and_pins_asset_to_human_message(
    slack_committed_chat_setup, monkeypatch, tmp_path, kind, partial
):
    setup = slack_committed_chat_setup
    tenant = setup["tenants"]["tenant_a"]
    session_factory = setup["session_factory"]
    suffix = uuid4().hex.upper()
    user_id = f"U{suffix}"
    channel_id = f"D{suffix}"
    file_id = f"F{suffix}"
    setup["fake_slack"].register_user(user_id, email=tenant["admin"].email)
    store = LocalObjectStore(data_root=str(tmp_path))

    if kind == "audio":
        data = b"\x00\x00\x00\x14ftypisom\x00\x00\x00\x00mp42"
        attachment = {"id": file_id, "name": "note.m4a", "mimetype": "audio/mp4", "subtype": "slack_audio"}
        advertised = f"https://files.slack.com/files-tmb/TTEST-{file_id}-abc123/download/note_audio.mp4"
    else:
        data = b"Synthetic Slack text attachment"
        attachment = {"id": file_id, "name": "sample.txt", "mimetype": "text/plain"}
        advertised = f"https://files.slack.com/files-pri/TTEST-{file_id}/sample.txt"
    info = {**attachment, "ims": [channel_id], "size": len(data), "url_private_download": advertised}
    # Mock only the HTTP boundary so the real downloader resolves the audio rendition.
    responses = [
        (json.dumps({"ok": True, "file": info}).encode(), "application/json"),
        (data, attachment["mimetype"]),
    ]
    if partial:
        responses.insert(0, (b'{"ok":false,"error":"file_not_found"}', "application/json"))
    fetch = AsyncMock(side_effect=responses)

    async def admit_without_invoking(tenant_id, chat_request, user_dto, access_token, **_kwargs):
        # Real turn prepare without running the model against the fixture's SAVEPOINT connection.
        await prepare_chat_turn_committed(tenant_id, chat_request, user_dto, access_token=access_token)
        return SlackCommittedChatTurnResult(reply_text="ok")

    monkeypatch.setattr(file_download, "_bounded_get", fetch)
    monkeypatch.setattr(ingress_service, "run_slack_chat_turn", admit_without_invoking)
    monkeypatch.setattr(chat_attachments, "app_db_session", db_session.app_db_session)
    monkeypatch.setattr(media_service, "get_object_store", lambda: store)
    caption = "Compare these attachments" if partial else ""
    event = make_message_event(user_id=user_id, channel_id=channel_id, text=caption, team_id="T_TENANT_A")
    event["files"] = [
        *([{"id": f"FBAD{suffix}", "name": "unavailable.txt"}] if partial else []),
        attachment,
    ]
    message = parse_message_event(event)
    assert message is not None

    async with session_factory() as session:
        repo = SlackRepository(session)
        endpoint = await repo.get_endpoint_by_key(setup["endpoint_keys"]["tenant_a"])
        assert endpoint is not None
        endpoint_id = endpoint.id
        await ingress_service.SlackIngressService(session).handle_message(message, endpoint.id)
        await session.commit()

    assert fetch.await_args_list[-2].kwargs["query"]["file"] == file_id
    assert (
        fetch.await_args_list[-1].args[0] == f"https://files.slack.com/files-pri/TTEST-{file_id}/{attachment['name']}"
    )
    async with session_factory() as session:
        link = await SlackRepository(session).get_thread_link(tenant["tenant"].id, channel_id, endpoint_id=endpoint_id)
        assert link is not None
        row = await session.scalar(
            select(ThreadMainMessage).where(
                ThreadMainMessage.thread_id == link.chat_thread_id, ThreadMainMessage.type == "human"
            )
        )
        assert row is not None
        parts = row.message_metadata["content_parts"]
        if partial:
            text, failed, part = parts
            assert text == {"type": "text", "text": caption}
            assert failed["status"] == "failed"
            assert failed["filename"] == "unavailable.txt"
            assert "media_id" not in failed
        else:
            (part,) = parts
        assert part["status"] == "ready"
        assert part["filename"] == attachment["name"]
        assert part["type"] == kind
        asset = await session.get(MediaAsset, part["media_id"])
        assert asset is not None
        assert (asset.kind, asset.mime_type) == (kind, attachment["mimetype"])
        assert asset.tenant_id == tenant["tenant"].id
        assert asset.thread_id == link.chat_thread_id
        assert asset.created_by == tenant["admin"].id
        assert asset.pinned_message_id == row.message_id
        assert await store.get_bytes(asset.storage_ref) == data
        await session.commit()
