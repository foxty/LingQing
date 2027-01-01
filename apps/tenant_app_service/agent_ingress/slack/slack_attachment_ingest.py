"""Import Slack files into the shared chat attachment store."""

import re
from dataclasses import dataclass

from apps.shared.common.exceptions import DomainException
from apps.shared.infra.logging import get_logger
from apps.tenant_app_service.agent_ingress.slack.client import SlackClientPort, SlackFileDownloadError
from apps.tenant_app_service.agent_ingress.slack.slack_inbound_media import SlackInboundMediaRef
from apps.tenant_app_service.chat.application.chat_attachments import MAX_UPLOAD_BYTES, ingest_chat_media
from apps.tenant_app_service.chat.dtos.content_parts import MAX_CONTENT_PARTS, MediaPart, MediaPartInput

logger = get_logger(__name__)

_MAX_DOWNLOADS = 10
_MIME_FALLBACK = "application/octet-stream"


@dataclass(frozen=True)
class SlackAttachmentImport:
    parts: list[MediaPartInput | MediaPart]
    has_ready: bool
    incomplete: bool


async def ingest_slack_attachments(
    refs: tuple[SlackInboundMediaRef, ...],
    *,
    client: SlackClientPort,
    bot_token: str,
    channel_id: str,
    tenant_id: int,
    thread_id: str,
    user_id: int,
    can_upload: bool,
) -> SlackAttachmentImport:
    parts: list[MediaPartInput | MediaPart] = []
    has_ready = False
    incomplete = False
    remaining = MAX_UPLOAD_BYTES
    # Reserve one part for text, if the message also has a caption.
    max_files = MAX_CONTENT_PARTS - 1
    for index, ref in enumerate(refs[:max_files]):
        if can_upload and index < _MAX_DOWNLOADS and remaining:
            try:
                download = await client.download_file(
                    bot_token=bot_token,
                    file_id=ref.slack_file_id,
                    channel_id=channel_id,
                    max_bytes=remaining,
                )
                remaining -= len(download.data)
                part = await ingest_chat_media(
                    tenant_id=tenant_id,
                    thread_id=thread_id,
                    user_id=user_id,
                    filename=download.filename,
                    data=download.data,
                    mime_type=download.mime_type,
                )
                parts.append(MediaPartInput.model_validate({"type": part["type"], "media_id": part["media_id"]}))
                has_ready = True
                continue
            except Exception as exc:
                # Keep partial imports usable, and do not log error bodies or signed download URLs.
                logger.warning(
                    "Slack attachment import failed tenant=%s file_id=%s error_type=%s reason=%s",
                    tenant_id,
                    ref.slack_file_id,
                    type(exc).__name__,
                    _import_failure_reason(exc),
                )
        incomplete = True
        parts.append(
            MediaPart(
                type=ref.kind.value,
                filename=(ref.filename or ref.slack_file_id)[:255],
                mime_type=(ref.mime_type or _MIME_FALLBACK)[:255],
                status="failed",
            )
        )
    return SlackAttachmentImport(parts, has_ready, incomplete or len(refs) > max_files)


def _import_failure_reason(exc: Exception) -> str:
    if isinstance(exc, SlackFileDownloadError):
        return str(exc)
    if isinstance(exc, DomainException):
        # Validation messages may quote untrusted filenames and MIME types.
        code = exc.details.get("code")
        if isinstance(code, str) and re.fullmatch(r"chat_media_[a-z_]{1,64}", code):
            return code
    return type(exc).__name__
