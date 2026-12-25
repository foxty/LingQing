"""Lazy extraction tools for attachments on the admitted run trigger."""

from functools import partial
from typing import Annotated, Literal
from uuid import UUID

from langchain_core.runnables import RunnableConfig
from langchain_core.tools import tool
from pydantic import Field

from apps.shared.common.exceptions import ResourceNotFoundError
from apps.shared.infra.logging import get_logger
from apps.shared.media_processing.domain import MediaKind, MediaProcessingError, ProcessingMode
from apps.shared.media_processing.pipeline import ProcessingPipeline
from apps.shared.media_processing.service import ensure_processed
from apps.tenant_app_service.agents.context import extract_runtime_context
from apps.tenant_app_service.agents.tools.media.describe import describe_image
from apps.tenant_app_service.agents.tools.media.trigger_access import TriggerMedia, load_thread_pinned_media
from apps.tenant_app_service.agents.tools.tool_result import ToolResult

_MAX_CHARS = 32_000
logger = get_logger(__name__)


def safe_filename(asset: TriggerMedia) -> str:
    from apps.shared.media_processing.chat_manifest import sanitize_manifest_filename

    return sanitize_manifest_filename(asset.filename)


def _describe_mode_hint(mode: ProcessingMode) -> str | None:
    return "Use mode='ocr' for text if image description is unavailable." if mode == "describe" else None


def _extraction_error_result(exc: Exception, *, mode: ProcessingMode) -> ToolResult:
    hint = _describe_mode_hint(mode)
    if isinstance(exc, MediaProcessingError):
        message = str(exc) or "Could not extract the current attachment."
        retryable = "can be retried" in message.lower()
        return ToolResult.error_result(message, hint=hint, retryable=retryable)
    if isinstance(exc, ResourceNotFoundError):
        return ToolResult.error_result("Attachment is not available in this thread.", hint=hint)
    return ToolResult.error_result("Could not extract the current attachment.", hint=hint)


def _slice_extracted_text(text: str, *, offset: int, max_chars: int) -> tuple[str, bool, int]:
    total = len(text)
    if offset < 0 or offset >= total or max_chars <= 0:
        return "", offset < total, total
    end = min(total, offset + max_chars)
    return text[offset:end], end < total, total


async def _parse_media(
    config: RunnableConfig,
    media_id: str,
    *,
    kind: MediaKind,
    mode: ProcessingMode,
    max_chars: int,
    offset: int = 0,
) -> ToolResult:
    unavailable = "Attachment is not available in this thread for this type."
    try:
        selected_id = UUID(media_id)
    except (ValueError, AttributeError, TypeError):
        return ToolResult.error_result(unavailable)
    if str(selected_id) != media_id.lower():
        return ToolResult.error_result(unavailable)

    try:
        runtime = extract_runtime_context(config)
        assets = await load_thread_pinned_media(config, runtime, media_id=selected_id)
        asset = next((item for item in assets if item.kind == kind), None)
        if asset is None:
            return ToolResult.error_result(unavailable)
        pipeline = None
        if mode == "describe":
            pipeline = ProcessingPipeline(image_describer=partial(describe_image, config, runtime.tenant.tenant_id))
        artifact = await ensure_processed(asset.access, mode=mode, pipeline=pipeline)
    except Exception as exc:
        logger.warning(
            "trigger_media_extraction_failed mode=%s error_type=%s error=%s",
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
        }
        payload.update(filename=safe_filename(asset), mime_type=asset.mime_type)
    else:
        payload = {
            field: text[:max_chars],
            "truncated": artifact.truncated or len(text) > max_chars,
        }
    if kind == "image":
        payload["mode"] = mode
    if kind == "audio":
        if artifact.duration_sec is not None:
            payload["duration_sec"] = artifact.duration_sec
        port = (config.get("configurable") or {}).get("agent_run_port")
        project = getattr(port, "project_audio_transcript", None)
        if asset.pinned_message_id and text and callable(project):
            try:
                await project(
                    tenant_id=runtime.tenant.tenant_id,
                    user_id=runtime.user.user_id,
                    thread_id=runtime.thread_id,
                    message_id=asset.pinned_message_id,
                    media_id=selected_id,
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
    """List pinned attachments in this thread (any message you uploaded) with media_id values for parse_* tools."""
    try:
        assets = await load_thread_pinned_media(config, extract_runtime_context(config))
    except Exception as exc:
        logger.warning("trigger_media_list_failed error_type=%s", type(exc).__name__)
        return ToolResult.error_result("Could not list attachments in this thread.")
    return ToolResult.success(
        {
            "parts": [
                {
                    "media_id": asset.media_id,
                    "type": asset.kind,
                    "filename": safe_filename(asset),
                    "mime_type": asset.mime_type,
                }
                for asset in assets
            ]
        }
    )


@tool
async def parse_document(
    media_id: str,
    config: RunnableConfig,
    max_chars: Annotated[int | None, Field(ge=1, le=_MAX_CHARS)] = None,
    offset: Annotated[
        int,
        Field(
            ge=0,
            description=(
                "Character offset into the cached extracted text for this media_id. "
                "Use a higher offset when truncated=true to read the next window (max_chars does not skip ahead)."
            ),
        ),
    ] = 0,
) -> ToolResult:
    """Extract text from a pinned file in this thread by media_id.

    Extraction runs once per file and is cached; repeat calls with offset page through the result.
    Chat uploads are not readable via workspace or bash tools — use this tool only.
    """
    return await _parse_media(
        config,
        media_id,
        kind="file",
        mode="document",
        max_chars=max_chars or _MAX_CHARS,
        offset=offset,
    )


@tool
async def parse_image(
    media_id: Annotated[
        str,
        Field(
            description=(
                "UUID of a pinned image in this thread (from list_thread_media or the attachment manifest). "
                "Not a URL or file path."
            ),
        ),
    ],
    config: RunnableConfig,
    mode: Annotated[
        Literal["describe", "ocr"],
        Field(
            description=(
                "describe (default): vision summary of what is in the image. "
                "ocr: extract visible text (signs, screenshots, scanned text); use when you need exact wording."
            ),
        ),
    ] = "describe",
) -> ToolResult:
    """Read a pinned image attachment by media_id.

    Use list_thread_media when you need valid IDs. Choose mode describe for scene/content summary;
    choose ocr when the user cares about text printed in the image. Results are cached per thread.
    """
    return await _parse_media(config, media_id, kind="image", mode=mode, max_chars=_MAX_CHARS)


@tool
async def parse_audio(media_id: str, config: RunnableConfig) -> ToolResult:
    """Transcribe an audio attachment you sent in this thread, using its media ID."""
    return await _parse_media(config, media_id, kind="audio", mode="audio", max_chars=_MAX_CHARS)
