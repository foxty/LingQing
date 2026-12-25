import json
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest

from apps.shared.media_processing.domain import MediaProcessingError
from apps.shared.media_processing.dtos import ProcessedMediaArtifact
from tests.unit.agents.conftest import trigger_media

from apps.tenant_app_service.agents.system_agent_config import get_config_loader
from apps.tenant_app_service.agents.tools.media import list_thread_media, parse_audio, parse_document, parse_image
from apps.tenant_app_service.agents.tools.tool_result import ToolResultStatus

PARSE_TOOLS_MODULE = "apps.tenant_app_service.agents.tools.media.parse_tools"


@pytest.mark.asyncio
async def test_parse_rejects_non_uuid_and_unpinned_before_processing(agent_runtime, monkeypatch):
    load = AsyncMock(return_value=[])
    ensure = AsyncMock()
    monkeypatch.setattr(f"{PARSE_TOOLS_MODULE}.load_thread_pinned_media", load)
    monkeypatch.setattr(f"{PARSE_TOOLS_MODULE}.ensure_processed", ensure)
    config = {"configurable": {"runtime": agent_runtime.model_dump()}}
    invalid = await parse_document.ainvoke({"media_id": "https://example.invalid/original.txt"}, config=config)
    assert invalid.status == ToolResultStatus.ERROR
    assert "https://" not in invalid.content
    load.assert_not_awaited()
    media_id = str(uuid4())
    unavailable = await parse_document.ainvoke({"media_id": media_id}, config=config)
    assert unavailable.status == ToolResultStatus.ERROR
    load.assert_awaited_once()
    ensure.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("tool", "kind", "mode", "field", "extra_args"),
    [
        (parse_document, "file", "document", "text", {"max_chars": 3}),
        (parse_image, "image", "ocr", "description", {"mode": "ocr"}),
        (parse_audio, "audio", "audio", "transcript", {}),
    ],
)
async def test_parse_tools_return_only_bounded_text(
    agent_runtime, monkeypatch, tool, kind, mode, field, extra_args
):
    media_id = str(uuid4())
    read = AsyncMock()
    media = trigger_media(agent_runtime, media_id, kind, "application/octet-stream", "internal/attachment.test", 9, read)
    monkeypatch.setattr(f"{PARSE_TOOLS_MODULE}.load_thread_pinned_media", AsyncMock(return_value=[media]))
    artifact = ProcessedMediaArtifact(mode=mode, filename="unused", mime_type=media.mime_type, **{field: "sample data"})
    process = AsyncMock(return_value=artifact)
    monkeypatch.setattr(f"{PARSE_TOOLS_MODULE}.ensure_processed", process)
    config = {"configurable": {"runtime": agent_runtime.model_dump()}}
    result = await tool.ainvoke({"media_id": media_id, **extra_args}, config=config)
    payload = json.loads(result.content)
    assert result.status == ToolResultStatus.SUCCESS
    assert payload[field] == ("sam" if kind == "file" else "sample data")
    assert payload["truncated"] is (kind == "file")
    assert "internal/" not in result.content
    process.assert_awaited_once_with(media.access, mode=mode, pipeline=None)
    read.assert_not_awaited()
    listed = await list_thread_media.ainvoke({}, config=config)
    assert json.loads(listed.content)["parts"][0]["filename"] == "attachment.test"


@pytest.mark.asyncio
async def test_parse_document_pages_cached_text_with_offset(agent_runtime, monkeypatch):
    media_id = str(uuid4())
    media = trigger_media(agent_runtime, media_id, "file", "text/plain", "sample.txt", 9, AsyncMock())
    monkeypatch.setattr(f"{PARSE_TOOLS_MODULE}.load_thread_pinned_media", AsyncMock(return_value=[media]))
    artifact = ProcessedMediaArtifact(
        mode="document",
        filename="sample.txt",
        mime_type="text/plain",
        text="abcdefghijklmnopqrst",
    )
    monkeypatch.setattr(f"{PARSE_TOOLS_MODULE}.ensure_processed", AsyncMock(return_value=artifact))
    config = {"configurable": {"runtime": agent_runtime.model_dump()}}

    first = await parse_document.ainvoke({"media_id": media_id, "max_chars": 5, "offset": 0}, config=config)
    payload = json.loads(first.content)
    assert payload["text"] == "abcde"
    assert payload["total_chars"] == 20
    assert payload["offset"] == 0
    assert payload["truncated"] is True

    second = await parse_document.ainvoke({"media_id": media_id, "max_chars": 5, "offset": 5}, config=config)
    payload2 = json.loads(second.content)
    assert payload2["text"] == "fghij"
    assert payload2["offset"] == 5


@pytest.mark.asyncio
async def test_parse_image_describe_surfaces_media_processing_error(agent_runtime, monkeypatch):
    media_id = str(uuid4())
    media = trigger_media(agent_runtime, media_id, "image", "image/png", "test.png", 9, AsyncMock())
    monkeypatch.setattr(f"{PARSE_TOOLS_MODULE}.load_thread_pinned_media", AsyncMock(return_value=[media]))
    monkeypatch.setattr(
        f"{PARSE_TOOLS_MODULE}.ensure_processed",
        AsyncMock(side_effect=MediaProcessingError("The selected model does not support image description")),
    )
    config = {"configurable": {"runtime": agent_runtime.model_dump()}}
    result = await parse_image.ainvoke({"media_id": media_id, "mode": "describe"}, config=config)
    assert result.status == ToolResultStatus.ERROR
    assert "does not support image description" in result.content


def test_parse_tool_limits_are_defined_in_platform_tool_specs():
    specs = get_config_loader().get_platform_tool_specs()
    for name in ("parse_document", "parse_image", "parse_audio"):
        assert specs[name]["limit"] >= 1


@pytest.mark.asyncio
async def test_audio_history_projection_uses_pinned_message(agent_runtime, monkeypatch):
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
    monkeypatch.setattr(f"{PARSE_TOOLS_MODULE}.load_thread_pinned_media", AsyncMock(return_value=[media]))
    artifact = ProcessedMediaArtifact(
        mode="audio", filename=media.filename, mime_type=media.mime_type, transcript="sample"
    )
    monkeypatch.setattr(f"{PARSE_TOOLS_MODULE}.ensure_processed", AsyncMock(return_value=artifact))
    project = AsyncMock()
    config = {
        "configurable": {
            "runtime": agent_runtime.model_dump(),
            "agent_run_port": SimpleNamespace(project_audio_transcript=project),
        }
    }

    await parse_audio.ainvoke({"media_id": str(media_id)}, config=config)

    project.assert_awaited_once_with(
        tenant_id=agent_runtime.tenant.tenant_id,
        user_id=agent_runtime.user.user_id,
        thread_id=agent_runtime.thread_id,
        message_id=pinned_message_id,
        media_id=media_id,
        transcript="sample",
    )