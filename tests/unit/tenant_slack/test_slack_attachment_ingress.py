"""Verify attachment-only and partial Slack turns at the ingress boundary."""

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

import pytest

from apps.shared.common.exceptions import AuthorizationError, ResourceNotFoundError, ValidationError
from apps.tenant_app_service.agent_ingress.slack import ingress_service, slack_attachment_ingest
from apps.tenant_app_service.agent_ingress.slack.client import (
    SlackDownloadedFile,
    SlackFileDownloadError,
    download_slack_file,
    file_download,
)
from apps.tenant_app_service.agent_ingress.slack.domain import SlackIngressAdmissionOutcome, parse_message_event
from apps.tenant_app_service.agent_ingress.slack.messages import SlackMessageKey, slack_user_message
from apps.tenant_app_service.agent_ingress.slack.webhook_auth import SlackWebhookAuthFailure

_EVENT = {"type": "message", "channel": "DSYNTH", "channel_type": "im", "user": "USYNTH", "ts": "1.0", "team": "TSYNTH"}


@pytest.fixture
def ingress(monkeypatch):
    endpoint = SimpleNamespace(id=1, tenant_id=2, agent_id=3, enabled=True, platform_config={})
    client = SimpleNamespace(download_file=AsyncMock(), chat_post_ephemeral=AsyncMock())
    identity = SimpleNamespace(resolve_slack_user=AsyncMock(return_value=SimpleNamespace(user_id=4, action="allow")))
    db = SimpleNamespace(commit=AsyncMock())
    service = ingress_service.SlackIngressService(
        db, client=client, identity_service=identity, token_issuer=MagicMock()
    )
    service.repo = MagicMock()
    service.repo.decrypt_bot_token.return_value = "xoxb-test"
    service.repo.slack_team_id.return_value = "TSYNTH"
    service.repo.slack_bot_user_id.return_value = "UBOT"
    service.repo.is_message_already_processed = AsyncMock(return_value=True)
    service._get_endpoint = AsyncMock(return_value=endpoint)
    service._resolve_thread_id = AsyncMock(return_value=("thread-synth", 3))
    service._build_user_dto = AsyncMock(
        return_value=(SimpleNamespace(id=4, tenant_id=2, username="synthetic", role="admin"), "tenant-synth")
    )
    monkeypatch.setattr(ingress_service, "user_has_chat_access", AsyncMock(return_value=True))
    monkeypatch.setattr(ingress_service, "require_slack_attachment_agent_access", AsyncMock())
    monkeypatch.setattr(ingress_service, "require_attachment_thread", AsyncMock())
    monkeypatch.setattr(
        ingress_service,
        "run_slack_chat_turn",
        AsyncMock(
            return_value=SimpleNamespace(
                run_id=None, message_id="m1", session_id="s1", thinking_ts=None, reply_text="ok", turn_started_at=None
            )
        ),
    )
    monkeypatch.setattr(ingress_service, "resolve_feedback_message_id", AsyncMock(return_value=None))
    monkeypatch.setattr(ingress_service, "load_open_url_host_actions_for_turn", AsyncMock(return_value=[]))
    monkeypatch.setattr(ingress_service, "deliver_slack_turn_reply", AsyncMock())
    return service, endpoint


def _file_event(*ids, caption=""):
    event = parse_message_event(
        {**_EVENT, "text": caption, "files": [{"id": file_id, "name": f"{file_id}.pdf"} for file_id in ids]}
    )
    assert event is not None
    return event


@pytest.mark.asyncio
@pytest.mark.parametrize(("caption", "failed_first"), [("", False), ("Compare these", True)])
async def test_ingests_files_in_authorized_thread_before_turn(ingress, monkeypatch, caption, failed_first):
    service, endpoint = ingress
    ids = ("FBAD", "FGOOD") if failed_first else ("FGOOD",)
    media_id = uuid4()
    data = b"%PDF-1"
    order = []

    async def download(**kwargs):
        order.append(kwargs["file_id"])
        assert kwargs["channel_id"] == "DSYNTH"
        service.db.commit.assert_awaited_once()
        ingress_service.require_slack_attachment_agent_access.assert_awaited_once()
        ingress_service.require_attachment_thread.assert_awaited_once()
        if kwargs["file_id"] == "FBAD":
            raise SlackFileDownloadError("Synthetic failure")
        return SlackDownloadedFile("test.pdf", "application/pdf", data)

    service.client.download_file.side_effect = download
    ingest = AsyncMock(
        return_value={
            "type": "file",
            "media_id": str(media_id),
            "filename": "test.pdf",
            "mime_type": "application/pdf",
            "status": "ready",
        }
    )
    monkeypatch.setattr(slack_attachment_ingest, "ingest_chat_media", ingest)

    await service.handle_message(_file_event(*ids, caption=caption), endpoint.id)

    assert order == list(ids)
    ingest.assert_awaited_once_with(
        tenant_id=2, thread_id="thread-synth", user_id=4, filename="test.pdf", data=data, mime_type="application/pdf"
    )
    request = ingress_service.run_slack_chat_turn.await_args.args[1]
    assert request.thread_id == "thread-synth"
    assert request.message.content == caption
    if failed_first:
        failure, ready = request.message.channel_media
        assert (failure.filename, failure.status, failure.media_id) == ("FBAD.pdf", "failed", None)
        assert ready.media_id == media_id
        assert service.client.chat_post_ephemeral.await_args.kwargs["text"] == slack_user_message(
            SlackMessageKey.ATTACHMENT_IMPORT_FAILED
        )
    else:
        assert [part.media_id for part in request.message.channel_media] == [media_id]
        service.client.chat_post_ephemeral.assert_not_awaited()


@pytest.mark.asyncio
async def test_file_only_failure_notifies_without_starting_turn(ingress, caplog):
    service, endpoint = ingress
    service.client.download_file.side_effect = SlackFileDownloadError(
        "Slack file download host or path is not approved"
    )
    with caplog.at_level("WARNING"):
        await service.handle_message(_file_event("FBAD"), endpoint.id)
    ingress_service.run_slack_chat_turn.assert_not_awaited()
    service.client.download_file.assert_awaited_once()
    assert service.client.chat_post_ephemeral.await_args.kwargs["text"] == slack_user_message(
        SlackMessageKey.ATTACHMENT_IMPORT_FAILED
    )
    assert "reason=Slack file download host or path is not approved" in caplog.text
    assert "https://" not in caplog.text


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("payload", "reason"),
    [
        (b'{"ok":false,"error":"missing_scope","response_metadata":"xoxb-test"}', " (missing_scope)"),
        (b'{"ok":false,"error":"https://example.test/?token=xoxb-test"}', ""),
    ],
)
async def test_download_log_excludes_raw_slack_response_and_token(ingress, monkeypatch, caplog, payload, reason):
    service, endpoint = ingress
    service.client.download_file = download_slack_file
    monkeypatch.setattr(file_download, "_bounded_get", AsyncMock(return_value=(payload, "application/json")))

    await service.handle_message(_file_event("FBAD"), endpoint.id)

    assert (
        f"file_id=FBAD error_type=SlackFileDownloadError reason=Slack file metadata unavailable{reason}" in caplog.text
    )
    assert "xoxb-test" not in caplog.text
    assert "https://" not in caplog.text
    ingress_service.run_slack_chat_turn.assert_not_awaited()


@pytest.mark.asyncio
async def test_file_only_with_denied_thread_shows_resource_error(ingress):
    service, endpoint = ingress
    ingress_service.require_attachment_thread.side_effect = ResourceNotFoundError("Synthetic denied thread")
    await service.handle_message(_file_event("FBAD"), endpoint.id)
    ingress_service.run_slack_chat_turn.assert_not_awaited()
    ingress_service.require_attachment_thread.assert_awaited_once()
    service.client.download_file.assert_not_awaited()
    from apps.tenant_app_service.agent_ingress.slack.messages import slack_chat_error_message

    assert service.client.chat_post_ephemeral.await_args.kwargs["text"] == slack_chat_error_message(
        ResourceNotFoundError("Synthetic denied thread")
    )


@pytest.mark.asyncio
async def test_storage_validation_failure_keeps_caption_and_reports_failed_part(ingress, monkeypatch, caplog):
    service, endpoint = ingress
    service.client.download_file.return_value = SlackDownloadedFile("test.pdf", "application/pdf", b"invalid")
    ingest = AsyncMock(
        side_effect=ValidationError(
            "Invalid content type: https://example.test/?token=private-value",
            details={"code": "chat_media_mime_mismatch", "filename": "private-name"},
        )
    )
    monkeypatch.setattr(slack_attachment_ingest, "ingest_chat_media", ingest)

    await service.handle_message(_file_event("FTEST", caption="Open this"), endpoint.id)

    ingest.assert_awaited_once()
    assert "reason=chat_media_mime_mismatch" in caplog.text
    assert "private-value" not in caplog.text
    assert "private-name" not in caplog.text
    request = ingress_service.run_slack_chat_turn.await_args.args[1]
    assert request.message.content == "Open this"
    (part,) = request.message.channel_media
    assert part.status == "failed"
    assert part.media_id is None
    service.client.chat_post_ephemeral.assert_awaited_once()


@pytest.mark.asyncio
async def test_agent_access_denial_prevents_any_file_processing(ingress):
    service, endpoint = ingress
    ingress_service.require_slack_attachment_agent_access.side_effect = AuthorizationError("Synthetic denied agent")
    await service.handle_message(_file_event("FGOOD", caption="Open this"), endpoint.id)
    service._resolve_thread_id.assert_not_awaited()
    service.client.download_file.assert_not_awaited()
    ingress_service.run_slack_chat_turn.assert_not_awaited()


@pytest.mark.asyncio
async def test_duplicate_delivery_does_not_schedule_attachment_work(ingress):
    service, endpoint = ingress
    service.run_handle_message_background = AsyncMock()
    result = await service.process_events_api_callback(
        endpoint=endpoint,
        payload={"type": "event_callback", "event": {**_EVENT, "files": [{"id": "FGOOD"}]}, "event_id": "EvSynth"},
        endpoint_label="synthetic",
    )
    assert result.admission.outcome is SlackIngressAdmissionOutcome.DUPLICATE
    service.run_handle_message_background.assert_not_called()
    service.client.download_file.assert_not_awaited()


@pytest.mark.asyncio
async def test_invalid_signature_does_not_claim_or_process_attachment(ingress):
    service, endpoint = ingress
    service.repo.get_endpoint_by_key = AsyncMock(return_value=endpoint)
    service.repo.decrypt_signing_secret.return_value = "synthetic-secret"
    service.run_handle_message_background = AsyncMock()
    result = await service.process_events_webhook(
        endpoint_key="synthetic",
        payload={"type": "event_callback", "event": {**_EVENT, "files": [{"id": "FGOOD"}]}, "event_id": "EvSynth"},
        body_text='{"type":"event_callback"}',
        slack_timestamp="",
        slack_signature="invalid",
    )
    assert result.auth_failure == SlackWebhookAuthFailure(error="invalid_signature")
    service.repo.is_message_already_processed.assert_not_awaited()
    service.run_handle_message_background.assert_not_called()
    service.client.download_file.assert_not_awaited()
