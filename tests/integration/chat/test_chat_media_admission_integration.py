"""Verify attachment ingress, atomic pinning, and timeline reads with Postgres."""

import importlib
import wave
from contextlib import asynccontextmanager
from dataclasses import replace
from io import BytesIO
from uuid import uuid4

import httpx
import pytest
from langchain_core.messages import AIMessage, ToolMessage
from sqlalchemy import delete, select

from apps.shared.common.exceptions import ResourceNotFoundError
from apps.shared.infra.db import session as db_sessions
from apps.shared.infra.db.models import AgentRun, ChatThread, MediaAsset
from apps.shared.infra.storage.local_object_store import LocalObjectStore
from apps.shared.llm_providers.domain import ModelProfileCategory
from apps.shared.llm_providers.dtos import (
    CreateLLMModelProfileRequest,
    CreateLLMProviderRequest,
    UpdateLLMDefaultsRequest,
)
from apps.shared.llm_providers.service import LLMProviderConfigService
from apps.shared.media_processing import cleanup
from apps.shared.media_processing.service import MediaProcessingService
from apps.shared.schemas.user import UserDTO
from apps.tenant_app_service.agents.extract import file_ref_access
from apps.tenant_app_service.agents.ports.run_scope import AgentRunScope
from apps.tenant_app_service.agents.tools.media import parse_tools, trigger_access
from apps.tenant_app_service.chat.application import chat_attachments
from apps.tenant_app_service.chat.application.chat_attachments import pin_chat_media
from apps.tenant_app_service.chat.application.ingress_mapper import build_human_admit_payload
from apps.tenant_app_service.chat.application.queries.history_adapters import main_timeline_row_to_api_message
from apps.tenant_app_service.chat.application.runs.thread_run_service import ThreadRunService
from apps.tenant_app_service.chat.infrastructure.adapters.agent_run_port_adapter import ChatAgentRunPort
from apps.tenant_app_service.chat.schemas import ChatRequest
from apps.tenant_app_service.server import app
from tests.integration.helpers.agent_runtime_stub import patch_agent_base_stub_llm, patch_turn_session_end_noop

pytestmark = pytest.mark.integration


@pytest.mark.asyncio
async def test_ingest_admit_pin_and_retire(pg_async_db_session, sample_tenant_user_thread, tmp_path, monkeypatch):
    db = pg_async_db_session
    thread, tenant_id, user_id = sample_tenant_user_thread
    user = UserDTO(id=user_id, username="test-media", role="admin", tenant_id=tenant_id, tenant_name="Test")
    media = MediaProcessingService(db, storage=LocalObjectStore(data_root=str(tmp_path)))
    uploaded = b"example document for a conversation"
    staged = await media.stage_upload(tenant_id, thread.id, user_id, f"test-{uuid4().hex}.txt", uploaded, "text/plain")
    assert await media.get(tenant_id, thread.id, staged.id) is None
    asset = await media.finish_upload(tenant_id, thread.id, staged.id, uploaded)
    assert await media.read(asset) == uploaded
    assert await media.get(tenant_id + 1, thread.id, asset.id) is None

    request = ChatRequest(
        tenant_id=tenant_id,
        agent_id=thread.agent_id,
        message={"role": "human", "content": "", "content_parts": [{"type": "file", "media_id": asset.id}]},
    )
    with pytest.raises(ResourceNotFoundError):
        await build_human_admit_payload(db, request=request, user=user, thread_id=f"test-{uuid4().hex}")
    admitted = await build_human_admit_payload(db, request=request, user=user, thread_id=thread.id)
    runs = ThreadRunService(db, tenant_id)
    message_id, _ = await runs.send_human_and_create_runs(
        thread_id=thread.id, content=admitted.content, message_metadata=admitted.metadata, agent_ids=[]
    )
    await pin_chat_media(db, user=user, thread_id=thread.id, media_ids=admitted.media_ids, message_id=message_id)

    row = await runs.main_repo.get_by_message_id(thread.id, message_id)
    history = main_timeline_row_to_api_message(row, thread_id=thread.id, default_agent_id=thread.agent_id)
    assert str(history.content_parts[0].media_id) == asset.id
    assert asset.expires_at is None and asset.pinned_message_id == message_id
    assert asset.artifact is None  # admitting a turn never extracts the upload

    @asynccontextmanager
    async def test_session():
        yield db
        await db.flush()

    monkeypatch.setattr(cleanup, "app_db_session", test_session)
    assert await cleanup.cleanup_media_assets(tenant_id=tenant_id, storage=media.storage) == 0
    await db.execute(delete(ChatThread).where(ChatThread.tenant_id == tenant_id, ChatThread.id == thread.id))
    assert await media.get(tenant_id, thread.id, asset.id) is None
    assert await media.storage.get_bytes(asset.storage_ref) == uploaded  # retained only for retryable cleanup
    assert await cleanup.cleanup_media_assets(tenant_id=tenant_id + 1, storage=media.storage) == 0
    assert await cleanup.cleanup_media_assets(tenant_id=tenant_id, storage=media.storage) == 1
    with pytest.raises(FileNotFoundError):
        await media.storage.get_bytes(asset.storage_ref)


@pytest.mark.asyncio
async def test_stream_audio_only_turn_projects_transcript(committed_chat_setup, tmp_path, monkeypatch):
    """Use actual upload, run, tool executor, extraction cache, and history; stub LLM and STT."""
    ensure_extracted_mod = importlib.import_module("apps.tenant_app_service.agents.extract.ensure_extracted")
    for module in (trigger_access, chat_attachments, file_ref_access, ensure_extracted_mod, parse_tools):
        monkeypatch.setattr(module, "app_db_session", db_sessions.app_db_session)

    setup = committed_chat_setup
    async with setup["session_local"].begin() as db:
        registry = LLMProviderConfigService(setup["tenant_id"], db)
        provider = await registry.create_provider(
            CreateLLMProviderRequest(
                display_name=f"test-provider-{uuid4().hex}", api_base="https://speech.test/v1", api_key=uuid4().hex
            )
        )
        profile = await registry.create_profile(
            CreateLLMModelProfileRequest(
                name=f"test-stt-{uuid4().hex}",
                category=ModelProfileCategory.STT,
                provider_id=provider.id,
                model_id="test-transcriber",
                source="custom",
            )
        )
        await registry.update_defaults(UpdateLLMDefaultsRequest(stt_profile_id=profile.id))

    recording = BytesIO()
    with wave.open(recording, "wb") as wav:
        wav.setparams((1, 2, 8000, 0, "NONE", "not compressed"))
        wav.writeframes(b"\x00\x00" * 800)
    audio = recording.getvalue()
    transcript = "A synthetic conversation attachment."
    calls = []

    async def transcribe(model, data, filename, mime_type, **_kwargs):
        calls.append((model.profile_id, model.model_id, data, filename, mime_type))
        return transcript, 0.1

    monkeypatch.setattr(parse_tools, "transcribe_audio", transcribe)
    patch_turn_session_end_noop(monkeypatch)
    thread_url = f"/threads/{setup['thread_id']}"
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(
        transport=transport, base_url="http://testserver", headers=setup["owner_headers"]
    ) as client:
        upload = await client.post(f"{thread_url}/chat-media", files={"file": ("sample.wav", audio, "audio/wav")})
        assert upload.status_code == 201, upload.text
        media_id = upload.json()["media_id"]
        assert (await client.get(f"{thread_url}/chat-media/{media_id}")).content == audio
        assert calls == []
        async with setup["session_local"]() as db:
            audio_asset = await db.get(MediaAsset, media_id)
            audio_file_ref = audio_asset.storage_ref

        async def fake_llm(_agent, state, _config):
            messages = list(state["messages"])
            result = next((message for message in reversed(messages) if isinstance(message, ToolMessage)), None)
            if result is None:
                reply = AIMessage(
                    content="",
                    tool_calls=[{"id": "test-stt", "name": "parse_audio", "args": {"file_ref": audio_file_ref}}],
                )
            else:
                assert transcript in result.content
                reply = AIMessage(content="Read the synthetic recording.")
            return {"messages": [*messages, reply], "loop_count": state.get("loop_count", 0) + 1}

        patch_agent_base_stub_llm(monkeypatch, on_llm_call=fake_llm)
        response = await client.post(
            "/chat/stream",
            json={
                "tenant_id": setup["tenant_id"],
                "agent_id": setup["agent_id"],
                "thread_id": setup["thread_id"],
                "message": {"role": "human", "content": "", "content_parts": [{"type": "audio", "media_id": media_id}]},
            },
        )
        assert response.status_code == 200 and "session_started" in response.text, response.text
        assert calls == [(profile.id, profile.model_id, audio, "sample.wav", "audio/wav")], response.text
        history = await client.get(f"{thread_url}/messages")
        assert history.status_code == 200, history.text
        assert any(
            part.get("transcript") == transcript
            for message in history.json()["messages"]
            for part in message.get("content_parts") or []
        ), history.text

    async with setup["session_local"]() as db:
        asset = await db.get(MediaAsset, media_id)
        assert asset is not None
        assert asset.artifact is None  # extract artifacts live in workspace .cache/, not MediaAsset.artifact
        run = await db.scalar(select(AgentRun).where(AgentRun.thread_id == setup["thread_id"]))

    scope = AgentRunScope(setup["tenant_id"], setup["thread_id"], run.id, setup["agent_id"])
    port = ChatAgentRunPort(tenant_id=scope.tenant_id, agent_id=scope.agent_id, run_id=scope.run_id)
    references = await port.load_thread_media_references(scope, user_id=setup["owner_id"])
    assert [str(ref.media_id) for ref in references] == [media_id]
    assert not await port.load_thread_media_references(scope, user_id=setup["owner_id"] + 1)
    assert not await port.load_thread_media_references(replace(scope, run_id=str(uuid4())), user_id=setup["owner_id"])
