import json
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest

from apps.shared.common.exceptions import ResourceNotFoundError
from apps.shared.media_processing.domain import MediaProcessingError
from apps.shared.media_processing.dtos import ProcessedMediaArtifact
from apps.tenant_app_service.agents.extract import AuthorizedFileSource
from tests.unit.agents.conftest import trigger_media

from apps.tenant_app_service.agents.system_agent_config import get_config_loader
from apps.tenant_app_service.agents.tools.media import list_thread_media, parse_audio, parse_document, parse_image
from apps.tenant_app_service.agents.tools.tool_result import ToolResultStatus

PARSE_TOOLS_MODULE = "apps.tenant_app_service.agents.tools.media.parse_tools"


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
        (parse_image, "image", "ocr", "description", {"mode": "ocr"}),
        (parse_audio, "audio", "audio", "transcript", {}),
    ],
)
async def test_parse_tools_return_only_bounded_text(
    agent_runtime, monkeypatch, tool, kind, mode, field, extra_args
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
    result = await tool.ainvoke({"file_ref": media.file_ref, **extra_args}, config=config)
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
async def test_parse_image_describe_surfaces_media_processing_error(agent_runtime, monkeypatch):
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