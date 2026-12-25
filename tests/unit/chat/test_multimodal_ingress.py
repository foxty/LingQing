from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

import pytest
from pydantic import ValidationError as DTOValidationError

from apps.shared.common.exceptions import ResourceNotFoundError
from apps.shared.schemas.user import UserDTO
from apps.tenant_app_service.chat.application import chat_attachments
from apps.tenant_app_service.chat.application.ingress_mapper import (
    IngressMapper,
    build_human_admit_payload,
)
from apps.tenant_app_service.chat.application.queries.history_adapters import main_timeline_row_to_api_message
from apps.tenant_app_service.chat.dtos.content_parts import ArtifactPart, MediaPart, MediaPartInput
from apps.tenant_app_service.chat.application.media_manifest import (
    build_media_manifest_content,
    media_parts_from_message_metadata,
)
from apps.tenant_app_service.chat.schemas import ChatRequest, SimpleMessage


def _request(**kwargs) -> ChatRequest:
    return ChatRequest(tenant_id=1, agent_id=1, **kwargs)


@pytest.mark.asyncio
async def test_ordered_parts_round_trip_through_history(monkeypatch):
    media_id = uuid4()
    request = _request(
        message={
            "role": "human",
            "content": "fallback",
            "content_parts": [
                {"type": "text", "text": "compare "},
                {"type": "file", "media_id": str(media_id)},
                {"type": "artifact", "artifact_id": 7},
                {"type": "text", "text": " with this"},
            ],
        },
        selected_artifact_ids=[7],
    )
    resolve_media = AsyncMock(
        return_value=MediaPart(type="file", media_id=media_id, filename="test.pdf", mime_type="application/pdf")
    )
    monkeypatch.setattr(chat_attachments, "resolve_pending_media", resolve_media)
    monkeypatch.setattr(
        "apps.tenant_app_service.chat.application.ingress_mapper.resolve_artifacts",
        AsyncMock(return_value={7: (ArtifactPart(artifact_id=7, artifact_type="report", title="Test report"), None)}),
    )
    user = UserDTO(id=2, username="test", role="member", tenant_id=1, tenant_name="Test")
    payload = await build_human_admit_payload(MagicMock(), request=request, user=user, thread_id="test-thread")
    assert payload.media_ids == (str(media_id),)
    assert payload.metadata["attached_artifacts"][0]["artifact_id"] == 7
    row = MagicMock(
        message_id="test-message",
        type="human",
        content=payload.content,
        message_metadata=payload.metadata,
        trigger_message_id=None,
        invoke_index=None,
        agent_run_id=None,
        agent_id=1,
        session_id=None,
        timestamp=None,
    )
    message = main_timeline_row_to_api_message(row, thread_id="test-thread", default_agent_id=1)
    assert [part.type for part in message.content_parts] == ["text", "file", "artifact", "text"]
    assert message.content_parts[1].filename == "test.pdf"
    assert "fallback" not in message.content


@pytest.mark.asyncio
async def test_slack_channel_media_uses_same_admit_contract_as_workbench(monkeypatch):
    """Slack attaches imports via ``SimpleMessage.from_channel_media``; admission matches workbench."""
    media_id = uuid4()
    msg = SimpleMessage.from_channel_media(
        "see attached",
        [MediaPartInput(type="file", media_id=media_id)],
    )
    resolve_media = AsyncMock(
        return_value=MediaPart(type="file", media_id=media_id, filename="slack.pdf", mime_type="application/pdf")
    )
    monkeypatch.setattr(chat_attachments, "resolve_pending_media", resolve_media)
    user = UserDTO(id=2, username="test", role="member", tenant_id=1, tenant_name="Test")
    payload = await build_human_admit_payload(MagicMock(), request=_request(message=msg), user=user, thread_id="t")
    ready = media_parts_from_message_metadata(payload.metadata)
    manifest = build_media_manifest_content(ready, tenant_id=1, thread_id="t")
    assert payload.media_ids == (str(media_id),)
    assert "slack.pdf" in manifest
    assert "file_ref=tenants/t1/media/chat/threads/t/" in manifest


@pytest.mark.asyncio
async def test_import_failure_is_not_a_usable_media_handle():
    msg = SimpleMessage.from_channel_media(
        "still send this", [MediaPart(type="file", filename="test.pdf", mime_type="application/pdf", status="failed")]
    )
    user = UserDTO(id=2, username="test", role="member", tenant_id=1, tenant_name="Test")
    payload = await build_human_admit_payload(MagicMock(), request=_request(message=msg), user=user, thread_id="t")
    assert payload.media_ids == ()
    assert payload.metadata["content_parts"][1]["status"] == "failed"
    assert "still send this" in payload.content


def test_public_input_cannot_spoof_file_metadata_or_storage_key():
    with pytest.raises(DTOValidationError):
        SimpleMessage(
            role="human",
            content="",
            content_parts=[{"type": "file", "media_id": str(uuid4()), "storage_ref": "test-key", "status": "ready"}],
        )


def test_plain_text_and_legacy_id_precedence():
    msg = SimpleMessage(role="human", content="text-only")
    assert IngressMapper.normalize(_request(message=msg)) == []
    parts = IngressMapper.normalize(_request(message=msg, selected_artifact_ids=[7], selected_artifact_id=8))
    assert parts[0].text == "text-only"
    assert parts[1].artifact_id == 7


@pytest.mark.asyncio
async def test_missing_asset_is_not_admitted(monkeypatch):
    db = MagicMock()
    monkeypatch.setattr(
        chat_attachments, "resolve_pending_media", AsyncMock(side_effect=ResourceNotFoundError("missing"))
    )
    request = _request(
        message={"role": "human", "content": "", "content_parts": [{"type": "file", "media_id": uuid4()}]}
    )
    user = UserDTO(id=2, username="test", role="member", tenant_id=1, tenant_name="Test")
    with pytest.raises(ResourceNotFoundError):
        await build_human_admit_payload(db, request=request, user=user, thread_id="test-thread")
