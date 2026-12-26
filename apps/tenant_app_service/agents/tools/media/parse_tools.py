"""Lazy extraction tools for chat attachments and workspace files."""

from functools import partial
from typing import Annotated, Literal
from uuid import UUID

from langchain_core.runnables import RunnableConfig
from langchain_core.tools import tool
from pydantic import Field

from apps.shared.common.exceptions import ResourceNotFoundError
from apps.shared.infra.logging import get_logger
from apps.shared.media_processing.chat_manifest import sanitize_manifest_filename
from apps.shared.media_processing.domain import MediaKind, MediaProcessingError, ProcessingMode
from apps.shared.media_processing.pipeline import ProcessingPipeline
from apps.tenant_app_service.agents.context import extract_runtime_context
from apps.tenant_app_service.agents.extract import authorize_file_source, ensure_extracted
from apps.tenant_app_service.agents.tools.media.describe import describe_image
from apps.tenant_app_service.agents.tools.media.trigger_access import load_thread_pinned_media
from apps.tenant_app_service.agents.tools.tool_result import ToolResult

_MAX_CHARS = 32_000
logger = get_logger(__name__)


def safe_filename(filename: str) -> str:
    return sanitize_manifest_filename(filename)


def _describe_mode_hint(mode: ProcessingMode) -> str | None:
    return "Use mode='ocr' for text if image description is unavailable." if mode == "describe" else None


def _extraction_error_result(exc: Exception, *, mode: ProcessingMode) -> ToolResult:
    hint = _describe_mode_hint(mode)
    if isinstance(exc, MediaProcessingError):
        message = str(exc) or "Could not extract file content."
        retryable = "can be retried" in message.lower()
        return ToolResult.error_result(message, hint=hint, retryable=retryable)
    return ToolResult.error_result("File is not available.", hint=hint)


def _slice_extracted_text(text: str, *, offset: int, max_chars: int) -> tuple[str, bool, int]:
    total = len(text)
    if offset < 0 or offset >= total or max_chars <= 0:
        return "", offset < total, total
    end = min(total, offset + max_chars)
    return text[offset:end], end < total, total


async def _parse_file_ref(
    config: RunnableConfig,
    file_ref: str,
    *,
    kind: MediaKind,
    mode: ProcessingMode,
    max_chars: int,
    offset: int = 0,
) -> ToolResult:
    try:
        runtime = extract_runtime_context(config)
        source = await authorize_file_source(file_ref, runtime=runtime, config=config, expected_kind=kind)
        pipeline = None
        if mode == "describe":
            pipeline = ProcessingPipeline(image_describer=partial(describe_image, config, runtime.tenant.tenant_id))
        artifact = await ensure_extracted(
            source,
            user_id=runtime.user.user_id,
            mode=mode,
            pipeline=pipeline,
        )
    except Exception as exc:
        logger.warning(
            "file_ref_extraction_failed mode=%s error_type=%s error=%s",
            mode,
            type(exc).__name__,
            exc,
            exc_info=not isinstance(exc, (MediaProcessingError, ResourceNotFoundError)),
        )
        return _extraction_error_result(exc, mode=mode)

    field = {"file": "text", "image": "description", "audio": "transcript"}[kind]
    text = getattr(artifact, field) or ""
    if kind == "file":
        slice_text, window_truncated, total_chars = _slice_extracted_text(text, offset=offset, max_chars=max_chars)
        payload: dict[str, str | bool | int | float] = {
            field: slice_text,
            "truncated": window_truncated or artifact.truncated,
            "total_chars": total_chars,
            "offset": offset,
            "file_ref": source.file_ref,
        }
        payload.update(filename=safe_filename(source.filename), mime_type=source.mime_type)
    else:
        payload = {
            field: text[:max_chars],
            "truncated": artifact.truncated or len(text) > max_chars,
            "file_ref": source.file_ref,
        }
    if kind == "image":
        payload["mode"] = mode
    if kind == "audio":
        if artifact.duration_sec is not None:
            payload["duration_sec"] = artifact.duration_sec
        port = (config.get("configurable") or {}).get("agent_run_port")
        project = getattr(port, "project_audio_transcript", None)
        if source.pinned_message_id and source.media_id and text and callable(project):
            try:
                await project(
                    tenant_id=runtime.tenant.tenant_id,
                    user_id=runtime.user.user_id,
                    thread_id=runtime.thread_id,
                    message_id=source.pinned_message_id,
                    media_id=UUID(source.media_id),
                    transcript=text,
                )
            except Exception as exc:
                logger.warning(
                    "audio_history_projection_failed error_type=%s",
                    type(exc).__name__,
                )
    return ToolResult.success(payload)


@tool
async def list_thread_media(config: RunnableConfig) -> ToolResult:
    """List pinned attachments in this thread with file_ref values for parse_* tools."""
    try:
        assets = await load_thread_pinned_media(config, extract_runtime_context(config))
    except Exception as exc:
        logger.warning("trigger_media_list_failed error_type=%s", type(exc).__name__)
        return ToolResult.error_result("Could not list attachments in this thread.")
    return ToolResult.success(
        {
            "parts": [
                {
                    "file_ref": asset.file_ref,
                    "type": asset.kind,
                    "filename": safe_filename(asset.filename),
                    "mime_type": asset.mime_type,
                }
                for asset in assets
            ]
        }
    )


@tool
async def parse_document(
    file_ref: Annotated[
        str,
        Field(
            description=(
                "Logical object key for a chat attachment (from manifest or list_thread_media) "
                "or a workspace-relative path (e.g. threads/<id>/report.html). "
                "Also accepts /workspace/... or tenants/.../workspace/u.../... aliases."
            ),
        ),
    ],
    config: RunnableConfig,
    max_chars: Annotated[int | None, Field(ge=1, le=_MAX_CHARS)] = None,
    offset: Annotated[
        int,
        Field(
            ge=0,
            description=(
                "Character offset into cached extracted text. "
                "Increase when truncated=true (max_chars does not skip ahead)."
            ),
        ),
    ] = 0,
) -> ToolResult:
    """Extract text from a file by file_ref (chat attachment key or workspace path).

    Extraction is cached under your workspace .cache/; repeat calls with offset page through the result.
    """
    return await _parse_file_ref(
        config,
        file_ref,
        kind="file",
        mode="document",
        max_chars=max_chars or _MAX_CHARS,
        offset=offset,
    )


@tool
async def parse_image(
    file_ref: Annotated[
        str,
        Field(
            description="file_ref for an image in chat (manifest) or under your workspace.",
        ),
    ],
    config: RunnableConfig,
    mode: Annotated[
        Literal["describe", "ocr"],
        Field(
            description=("describe (default): vision summary. ocr: extract visible text."),
        ),
    ] = "describe",
) -> ToolResult:
    """Describe or OCR an image by file_ref."""
    return await _parse_file_ref(config, file_ref, kind="image", mode=mode, max_chars=_MAX_CHARS)


@tool
async def parse_audio(
    file_ref: Annotated[str, Field(description="file_ref for audio in chat or workspace.")],
    config: RunnableConfig,
) -> ToolResult:
    """Transcribe audio by file_ref."""
    return await _parse_file_ref(config, file_ref, kind="audio", mode="audio", max_chars=_MAX_CHARS)
