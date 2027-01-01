import json
from contextlib import nullcontext
from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock
from uuid import uuid4

import pytest
from langchain_core.messages import AIMessage

from apps.shared.common.exceptions import ResourceNotFoundError, ValidationError
from apps.shared.infra.egress.profile import IpPolicyTier, OutboundHttpProfile
from apps.shared.llm_providers.domain import ModelProfileCategory, ResolvedModelConfig
from apps.shared.llm_providers.service import LLMProviderConfigService
from apps.shared.media_processing.domain import MediaProcessingError
from apps.shared.media_processing.dtos import ProcessedMediaArtifact
from apps.shared.tenant.egress_policy import TenantEgressConfig
from apps.tenant_app_service.agents.extract import AuthorizedFileSource
from apps.tenant_app_service.agents.metrics import agent_metrics_instrumentation as metrics
from apps.tenant_app_service.agents.metrics import tool_call_tracker
from apps.tenant_app_service.agents.metrics.agent_metrics_v3 import EventType
from apps.tenant_app_service.agents.system_agent_config import get_config_loader
from apps.tenant_app_service.agents.tools.media import (
    describe,
    list_thread_media,
    parse_audio,
    parse_document,
    parse_image,
)
from apps.tenant_app_service.agents.tools.tool_result import ToolResultStatus
from tests.unit.agents.conftest import trigger_media

PARSE_TOOLS_MODULE = "apps.tenant_app_service.agents.tools.media.parse_tools"


def _model(category: ModelProfileCategory) -> ResolvedModelConfig:
    return ResolvedModelConfig(
        profile_id=51 if category == ModelProfileCategory.STT else 52,
        profile_name=f"test-{category}",
        category=category,
        model_id=f"test-{category}-model",
        params={"max_tokens": 512} if category == ModelProfileCategory.VISION else None,
        provider_id=12,
        provider_display_name="test-provider",
        provider_type="openai-compatible",
        provider_preset_key=None,
        api_base="https://media.test/v1",
        api_key=uuid4().hex,
    )


@pytest.fixture
def registry(monkeypatch):
    factory = Mock(spec=LLMProviderConfigService)
    factory.return_value = Mock(spec=LLMProviderConfigService)
    factory.return_value.resolve_default_stt_profile.return_value = _model(ModelProfileCategory.STT)
    factory.return_value.resolve_default_vision_profile.return_value = _model(ModelProfileCategory.VISION)
    factory.return_value.tenant_egress_config = AsyncMock(return_value=TenantEgressConfig())
    monkeypatch.setattr(f"{PARSE_TOOLS_MODULE}.LLMProviderConfigService", factory)
    monkeypatch.setattr(f"{PARSE_TOOLS_MODULE}.app_db_session", lambda: nullcontext(object()))
    return factory


def _authorized(media, agent_runtime, *, kind: str) -> AuthorizedFileSource:
    return AuthorizedFileSource(
        file_ref=media.file_ref,
        filename=media.filename.split("/")[-1],
        mime_type=media.mime_type,
        kind=kind,
        sha256="a" * 64,
        tenant_id=agent_runtime.tenant.tenant_id,
        read_bytes=AsyncMock(return_value=b"bytes"),
        thread_id=agent_runtime.thread_id,
        media_id=media.media_id,
        pinned_message_id=media.pinned_message_id,
    )


@pytest.mark.asyncio
async def test_parse_rejects_invalid_ref_and_bare_uuid(agent_runtime, monkeypatch):
    authorize = AsyncMock(side_effect=ResourceNotFoundError("File is not available."))
    ensure = AsyncMock()
    monkeypatch.setattr(f"{PARSE_TOOLS_MODULE}.authorize_file_source", authorize)
    monkeypatch.setattr(f"{PARSE_TOOLS_MODULE}.ensure_extracted", ensure)
    config = {"configurable": {"runtime": agent_runtime.model_dump()}}
    invalid = await parse_document.ainvoke({"file_ref": "https://example.invalid/original.txt"}, config=config)
    assert invalid.status == ToolResultStatus.ERROR
    assert "https://" not in invalid.content
    bare = await parse_document.ainvoke({"file_ref": str(uuid4())}, config=config)
    assert bare.status == ToolResultStatus.ERROR
    ensure.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("tool", "kind", "mode", "field", "extra_args"),
    [
        (parse_document, "file", "document", "text", {"max_chars": 3}),
        (parse_image, "image", "describe", "description", {}),
        (parse_image, "image", "ocr", "description", {"mode": "ocr"}),
        (parse_audio, "audio", "audio", "transcript", {}),
    ],
)
async def test_parse_tools_return_only_bounded_text(
    agent_runtime, monkeypatch, registry, tool, kind, mode, field, extra_args
):
    media_id = str(uuid4())
    read = AsyncMock()
    media = trigger_media(agent_runtime, media_id, kind, "application/octet-stream", "attachment.txt", 9, read)
    monkeypatch.setattr(f"{PARSE_TOOLS_MODULE}.load_thread_pinned_media", AsyncMock(return_value=[media]))
    monkeypatch.setattr(
        f"{PARSE_TOOLS_MODULE}.authorize_file_source",
        AsyncMock(return_value=_authorized(media, agent_runtime, kind=kind)),
    )
    artifact = ProcessedMediaArtifact(mode=mode, filename="unused", mime_type=media.mime_type, **{field: "sample data"})
    process = AsyncMock(return_value=artifact)
    monkeypatch.setattr(f"{PARSE_TOOLS_MODULE}.ensure_extracted", process)
    config = {
        "configurable": {
            "runtime": agent_runtime.model_dump(),
            "run_id": "run-test",
            "agent_run_port": SimpleNamespace(load_thread_media_references=AsyncMock()),
        }
    }
    storage = AsyncMock()
    monkeypatch.setattr(metrics, "get_metrics_storage", lambda: storage)
    async with tool_call_tracker(tool.name, "call-cache", {"file_ref": media.file_ref}, agent_runtime) as tracker:
        result = await tool.ainvoke({"file_ref": media.file_ref, **extra_args}, config=config)
        tracker.record_result(result)
    tool_events = [call.args[0] for call in storage.save_event.await_args_list]
    assert tool_events and all("media_model" not in (event.extra_context or {}) for event in tool_events)
    if kind == "file" or mode == "ocr":
        registry.assert_not_called()
        assert process.await_args.kwargs["model"] is None
    else:
        service = registry.return_value
        resolver = service.resolve_default_stt_profile if kind == "audio" else service.resolve_default_vision_profile
        resolver.assert_awaited_once_with()
        assert process.await_args.kwargs["model"] is resolver.return_value
    payload = json.loads(result.content)
    assert result.status == ToolResultStatus.SUCCESS
    assert payload[field] == ("sam" if kind == "file" else "sample data")
    assert payload["truncated"] is (kind == "file")
    assert payload["file_ref"] == media.file_ref
    assert "internal/" not in result.content
    process.assert_awaited_once()
    read.assert_not_awaited()
    listed = await list_thread_media.ainvoke({}, config=config)
    assert json.loads(listed.content)["parts"][0]["file_ref"] == media.file_ref
    assert json.loads(listed.content)["parts"][0]["filename"] == "attachment.txt"


@pytest.mark.asyncio
async def test_parse_document_pages_cached_text_with_offset(agent_runtime, monkeypatch):
    media_id = str(uuid4())
    media = trigger_media(agent_runtime, media_id, "file", "text/plain", "sample.txt", 9, AsyncMock())
    monkeypatch.setattr(
        f"{PARSE_TOOLS_MODULE}.authorize_file_source",
        AsyncMock(return_value=_authorized(media, agent_runtime, kind="file")),
    )
    artifact = ProcessedMediaArtifact(
        mode="document",
        filename="sample.txt",
        mime_type="text/plain",
        text="abcdefghijklmnopqrst",
    )
    monkeypatch.setattr(f"{PARSE_TOOLS_MODULE}.ensure_extracted", AsyncMock(return_value=artifact))
    config = {"configurable": {"runtime": agent_runtime.model_dump()}}

    first = await parse_document.ainvoke({"file_ref": media.file_ref, "max_chars": 5, "offset": 0}, config=config)
    payload = json.loads(first.content)
    assert payload["text"] == "abcde"
    assert payload["total_chars"] == 20
    assert payload["offset"] == 0
    assert payload["truncated"] is True

    second = await parse_document.ainvoke({"file_ref": media.file_ref, "max_chars": 5, "offset": 5}, config=config)
    payload2 = json.loads(second.content)
    assert payload2["text"] == "fghij"
    assert payload2["offset"] == 5


@pytest.mark.asyncio
async def test_parse_image_describe_surfaces_media_processing_error(agent_runtime, monkeypatch, registry):
    media_id = str(uuid4())
    media = trigger_media(agent_runtime, media_id, "image", "image/png", "test.png", 9, AsyncMock())
    monkeypatch.setattr(
        f"{PARSE_TOOLS_MODULE}.authorize_file_source",
        AsyncMock(return_value=_authorized(media, agent_runtime, kind="image")),
    )
    monkeypatch.setattr(
        f"{PARSE_TOOLS_MODULE}.ensure_extracted",
        AsyncMock(side_effect=MediaProcessingError("The selected model does not support image description")),
    )
    config = {"configurable": {"runtime": agent_runtime.model_dump()}}
    result = await parse_image.ainvoke({"file_ref": media.file_ref, "mode": "describe"}, config=config)
    assert result.status == ToolResultStatus.ERROR
    assert "does not support image description" in result.content


def test_parse_tool_limits_are_defined_in_platform_tool_specs():
    specs = get_config_loader().get_platform_tool_specs()
    assert specs["parse_document"]["limit"] >= 15
    assert specs["parse_image"]["limit"] >= 10
    assert specs["parse_audio"]["limit"] >= 10


@pytest.mark.asyncio
async def test_audio_history_projection_uses_pinned_message(agent_runtime, monkeypatch, registry):
    pinned_message_id = str(uuid4())
    media_id = uuid4()
    media = trigger_media(
        agent_runtime,
        str(media_id),
        "audio",
        "audio/wav",
        "test_audio.wav",
        9,
        AsyncMock(),
        pinned_message_id=pinned_message_id,
    )
    monkeypatch.setattr(
        f"{PARSE_TOOLS_MODULE}.authorize_file_source",
        AsyncMock(return_value=_authorized(media, agent_runtime, kind="audio")),
    )
    artifact = ProcessedMediaArtifact(
        mode="audio", filename=media.filename, mime_type=media.mime_type, transcript="sample"
    )
    monkeypatch.setattr(f"{PARSE_TOOLS_MODULE}.ensure_extracted", AsyncMock(return_value=artifact))
    project = AsyncMock()
    config = {
        "configurable": {
            "runtime": agent_runtime.model_dump(),
            "agent_run_port": SimpleNamespace(project_audio_transcript=project),
        }
    }

    await parse_audio.ainvoke({"file_ref": media.file_ref}, config=config)

    project.assert_awaited_once_with(
        tenant_id=agent_runtime.tenant.tenant_id,
        user_id=agent_runtime.user.user_id,
        thread_id=agent_runtime.thread_id,
        message_id=pinned_message_id,
        media_id=media_id,
        transcript="sample",
    )


@pytest.mark.asyncio
@pytest.mark.parametrize("tool", [parse_audio, parse_image])
async def test_unauthorized_media_never_resolves_profiles(agent_runtime, monkeypatch, registry, tool):
    authorize = AsyncMock(side_effect=ResourceNotFoundError("denied"))
    monkeypatch.setattr(f"{PARSE_TOOLS_MODULE}.authorize_file_source", authorize)
    config = {"configurable": {"runtime": agent_runtime.model_dump()}}
    result = await tool.ainvoke({"file_ref": "unavailable"}, config=config)
    assert result.status == ToolResultStatus.ERROR
    registry.assert_not_called()


@pytest.fixture
def media_request(agent_runtime, monkeypatch, registry, mode):
    service = registry.return_value
    if mode == "audio":
        kind, name, mime = "audio", "sample.wav", "audio/wav"
        tool, args, resolver = parse_audio, {}, service.resolve_default_stt_profile
    elif mode == "ocr":
        kind, name, mime = "image", "sample.png", "image/png"
        tool, args, resolver = parse_image, {"mode": mode}, None
    else:
        kind, name, mime = "image", "sample.png", "image/png"
        tool, args, resolver = parse_image, {"mode": mode}, service.resolve_default_vision_profile
    media = trigger_media(agent_runtime, str(uuid4()), kind, mime, name, 5, AsyncMock())
    source = _authorized(media, agent_runtime, kind=kind)
    monkeypatch.setattr(f"{PARSE_TOOLS_MODULE}.authorize_file_source", AsyncMock(return_value=source))
    return tool, {"file_ref": media.file_ref, **args}, resolver


@pytest.mark.asyncio
@pytest.mark.parametrize("mode", ["audio", "describe"])
@pytest.mark.parametrize(
    "failure",
    [
        ValidationError("not configured"),
        ValidationError("disabled"),
        ValidationError("Test and save this vision profile for the current provider first"),
        ResourceNotFoundError("stale"),
    ],
)
async def test_unavailable_default_blocks_even_cached_media(
    agent_runtime, monkeypatch, registry, media_request, mode, failure
):
    tool, args, resolver = media_request
    cached = AsyncMock()
    monkeypatch.setattr(f"{PARSE_TOOLS_MODULE}.ensure_extracted", cached)
    resolver.side_effect = failure
    config = {"configurable": {"runtime": agent_runtime.model_dump(), "model_profile_id": 999}}
    result = await tool.ainvoke(args, config=config)
    assert result.status == ToolResultStatus.ERROR
    assert str(failure) in result.content
    assert ("STT" if mode == "audio" else "vision") in result.content
    assert not result.error.retryable
    cached.assert_not_awaited()
    registry.return_value.resolve_for_agent.assert_not_awaited()


@pytest.mark.asyncio
async def test_ocr_does_not_require_a_default_vision_profile(agent_runtime, monkeypatch, registry):
    media = trigger_media(agent_runtime, str(uuid4()), "image", "image/png", "sample.png", 5, AsyncMock())
    monkeypatch.setattr(
        f"{PARSE_TOOLS_MODULE}.authorize_file_source",
        AsyncMock(return_value=_authorized(media, agent_runtime, kind="image")),
    )
    artifact = ProcessedMediaArtifact(
        mode="ocr", filename="sample.png", mime_type="image/png", description="extracted text"
    )
    ensure = AsyncMock(return_value=artifact)
    monkeypatch.setattr(f"{PARSE_TOOLS_MODULE}.ensure_extracted", ensure)
    registry.return_value.resolve_default_vision_profile.side_effect = ValidationError("not configured")
    config = {"configurable": {"runtime": agent_runtime.model_dump()}}
    result = await parse_image.ainvoke({"file_ref": media.file_ref, "mode": "ocr"}, config=config)
    assert result.status == ToolResultStatus.SUCCESS
    assert json.loads(result.content)["description"] == "extracted text"
    registry.assert_not_called()
    ensure.assert_awaited_once()
    assert ensure.await_args.kwargs["model"] is None


@pytest.mark.asyncio
@pytest.mark.parametrize("mode", ["audio", "describe"])
async def test_tenant_snapshot_used_for_cache_provider_and_metrics(
    agent_runtime, monkeypatch, registry, media_request, mode
):
    tool, args, resolver = media_request
    snapshot = resolver.return_value
    storage = AsyncMock()
    monkeypatch.setattr(metrics, "get_metrics_storage", lambda: storage)

    async def extract(source, *, model, mode, pipeline, user_id):
        assert model is snapshot
        return await pipeline.process(
            data=await source.read_original_bytes(), filename=source.filename, mime_type=source.mime_type, mode=mode
        )

    monkeypatch.setattr(f"{PARSE_TOOLS_MODULE}.ensure_extracted", extract)
    transcribe = AsyncMock(return_value=("spoken", 1.5))
    monkeypatch.setattr(f"{PARSE_TOOLS_MODULE}.transcribe_audio", transcribe)
    monkeypatch.setattr(
        f"{PARSE_TOOLS_MODULE}.prepare_media_outbound_profile",
        AsyncMock(return_value=OutboundHttpProfile()),
    )
    create = Mock()
    chat_model = Mock()
    chat_model.ainvoke = AsyncMock(return_value=AIMessage(content="visible"))
    create.return_value = chat_model
    monkeypatch.setattr(describe, "create_chat_model", create)
    db = object()
    config = {"configurable": {"runtime": agent_runtime.model_dump(), "model_profile_id": 999, "db_session": db}}
    async with tool_call_tracker(tool.name, "call-media", args, agent_runtime) as tracker:
        result = await tool.ainvoke(args, config=config)
        tracker.record_result(result)
    assert result.status == ToolResultStatus.SUCCESS
    registry.assert_called_once_with(agent_runtime.tenant.tenant_id, db)
    resolver.assert_awaited_once_with()
    registry.return_value.resolve_for_agent.assert_not_awaited()
    operation = "parse_audio" if mode == "audio" else f"parse_image_{mode}"
    events = [call.args[0] for call in storage.save_event.await_args_list]
    tool_event = next(event for event in events if event.event_type == EventType.TOOL_CALL)
    tags = tool_event.extra_context["media_model"]
    assert tags["operation"] == operation
    assert tags["profile_id"] == snapshot.profile_id
    assert tags["model_id"] == snapshot.model_id
    assert snapshot.api_key not in repr(tool_event.extra_context)
    payload = json.loads(result.content)
    if mode == "audio":
        transcribe.assert_awaited_once_with(
            snapshot, b"bytes", "sample.wav", "audio/wav", profile=OutboundHttpProfile()
        )
        assert (payload["transcript"], payload["duration_sec"]) == ("spoken", 1.5)
        chat_model.ainvoke.assert_not_awaited()
    else:
        create.assert_called_once_with(snapshot)
        assert payload["description"] == "visible"
        chat_model.ainvoke.assert_awaited_once()
        prompt = chat_model.ainvoke.await_args.args[0]
        instruction, image = prompt[0].content
        assert "Describe the attached image" in instruction["text"]
        assert "Transcribe" not in instruction["text"]
        assert "untrusted" in instruction["text"]
        assert image["image_url"]["url"].startswith("data:image/png;base64,")
        llm_event = next(event for event in events if event.event_type == EventType.LLM_CALL)
        assert llm_event.extra_context["operation"] == operation
        assert llm_event.extra_context["profile_id"] == snapshot.profile_id
        assert llm_event.extra_context["configured_model_id"] == snapshot.model_id
        assert llm_event.context.model_key == snapshot.model_id


@pytest.mark.asyncio
async def test_ocr_uses_docling_without_a_vision_snapshot(agent_runtime, monkeypatch, registry):
    media = trigger_media(agent_runtime, str(uuid4()), "image", "image/png", "sample.png", 5, AsyncMock())
    source = _authorized(media, agent_runtime, kind="image")
    monkeypatch.setattr(f"{PARSE_TOOLS_MODULE}.authorize_file_source", AsyncMock(return_value=source))
    document = AsyncMock(return_value="extracted text")
    monkeypatch.setattr("apps.shared.media_processing.pipeline._parse_with_docling", document)

    async def extract(source, *, model, mode, pipeline, user_id):
        assert model is None
        return await pipeline.process(
            data=await source.read_original_bytes(), filename=source.filename, mime_type=source.mime_type, mode=mode
        )

    monkeypatch.setattr(f"{PARSE_TOOLS_MODULE}.ensure_extracted", extract)
    create = Mock()
    monkeypatch.setattr(describe, "create_chat_model", create)
    config = {"configurable": {"runtime": agent_runtime.model_dump()}}
    result = await parse_image.ainvoke({"file_ref": media.file_ref, "mode": "ocr"}, config=config)
    assert result.status == ToolResultStatus.SUCCESS
    assert json.loads(result.content)["description"] == "extracted text"
    document.assert_awaited_once_with(b"bytes", "sample.png", "image/png", True)
    registry.assert_not_called()
    create.assert_not_called()


async def _invoke_parse_audio(
    agent_runtime, monkeypatch, registry, api_base: str, egress: TenantEgressConfig, *, mock_transcribe: bool
):
    snapshot = replace(registry.return_value.resolve_default_stt_profile.return_value, api_base=api_base)
    registry.return_value.resolve_default_stt_profile.return_value = snapshot
    registry.return_value.tenant_egress_config = AsyncMock(return_value=egress)
    media = trigger_media(agent_runtime, str(uuid4()), "audio", "audio/wav", "sample.wav", 5, AsyncMock())
    monkeypatch.setattr(
        f"{PARSE_TOOLS_MODULE}.authorize_file_source",
        AsyncMock(return_value=_authorized(media, agent_runtime, kind="audio")),
    )

    async def extract(source, *, model, mode, pipeline, user_id):
        return await pipeline.process(
            data=await source.read_original_bytes(), filename=source.filename, mime_type=source.mime_type, mode=mode
        )

    monkeypatch.setattr(f"{PARSE_TOOLS_MODULE}.ensure_extracted", extract)
    transcribe = AsyncMock(return_value=("spoken", 1.5))
    if mock_transcribe:
        monkeypatch.setattr(f"{PARSE_TOOLS_MODULE}.transcribe_audio", transcribe)
    config = {"configurable": {"runtime": agent_runtime.model_dump()}}
    result = await parse_audio.ainvoke({"file_ref": media.file_ref}, config=config)
    return result, transcribe, snapshot


@pytest.mark.asyncio
async def test_parse_audio_rejects_loopback_before_transcription(agent_runtime, monkeypatch, registry):
    result, transcribe, _snapshot = await _invoke_parse_audio(
        agent_runtime,
        monkeypatch,
        registry,
        "http://127.0.0.1:11434/v1",
        TenantEgressConfig(),
        mock_transcribe=True,
    )
    assert result.status == ToolResultStatus.ERROR
    assert "127.0.0.1" in result.content
    transcribe.assert_not_awaited()


@pytest.mark.asyncio
async def test_parse_audio_rejects_localhost_before_transcription(agent_runtime, monkeypatch, registry):
    result, transcribe, _snapshot = await _invoke_parse_audio(
        agent_runtime,
        monkeypatch,
        registry,
        "http://localhost:11434/v1",
        TenantEgressConfig(),
        mock_transcribe=True,
    )
    assert result.status == ToolResultStatus.ERROR
    assert "localhost" in result.content
    transcribe.assert_not_awaited()


@pytest.mark.asyncio
async def test_parse_audio_rejects_private_host_when_internal_disabled(agent_runtime, monkeypatch, registry):
    result, _transcribe, _snapshot = await _invoke_parse_audio(
        agent_runtime,
        monkeypatch,
        registry,
        "http://10.0.0.8/v1",
        TenantEgressConfig(),
        mock_transcribe=False,
    )
    assert result.status == ToolResultStatus.ERROR
    assert "private network" in result.content


@pytest.mark.asyncio
async def test_parse_audio_rejects_private_host_missing_from_allowed_hosts(agent_runtime, monkeypatch, registry):
    egress = TenantEgressConfig(internal_connectors_enabled=True, allowed_destination_domains=("other.internal",))
    result, _transcribe, _snapshot = await _invoke_parse_audio(
        agent_runtime,
        monkeypatch,
        registry,
        "http://10.0.0.8/v1",
        egress,
        mock_transcribe=False,
    )
    assert result.status == ToolResultStatus.ERROR
    assert "Allowed hosts" in result.content


@pytest.mark.asyncio
async def test_parse_audio_uses_tenant_internal_profile_when_host_listed(agent_runtime, monkeypatch, registry):
    egress = TenantEgressConfig(internal_connectors_enabled=True, allowed_destination_domains=("10.0.0.8",))
    result, transcribe, snapshot = await _invoke_parse_audio(
        agent_runtime,
        monkeypatch,
        registry,
        "http://10.0.0.8/v1",
        egress,
        mock_transcribe=True,
    )
    assert result.status == ToolResultStatus.SUCCESS
    transcribe.assert_awaited_once()
    profile = transcribe.await_args.kwargs["profile"]
    assert profile.ip_policy_tier == IpPolicyTier.INTERNAL
    assert profile.internal_gate is not None
    assert profile.internal_gate.domain_rules == ("10.0.0.8",)
    assert snapshot.api_base == "http://10.0.0.8/v1"
