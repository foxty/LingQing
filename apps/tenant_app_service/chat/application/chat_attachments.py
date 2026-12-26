"""Authorize thread attachments independently of the underlying storage adapter."""

from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from apps.shared.common.exceptions import ResourceNotFoundError, ValidationError
from apps.shared.infra.db.models import MediaAsset
from apps.shared.infra.db.session import app_db_session
from apps.shared.media_processing.domain import coarse_ingress_byte_limit
from apps.shared.media_processing.validation import chat_media_upload_limits
from apps.shared.schemas.user import UserDTO
from apps.tenant_app_service.chat.dtos.content_parts import MediaPart, MediaPartInput, stored_content_parts
from apps.tenant_app_service.chat.infrastructure.persistence.main_message_repository import MainMessageRepository
from apps.tenant_app_service.chat.infrastructure.persistence.thread_repository import ThreadRepository

# Shared coarse limit before the media adapter verifies the actual modality.
MAX_UPLOAD_BYTES = coarse_ingress_byte_limit(chat_media_upload_limits())


async def require_attachment_thread(
    db: AsyncSession, *, tenant_id: int, thread_id: str, user_id: int, lock: bool = False
) -> None:
    if not await ThreadRepository(db).is_owned_by(thread_id, tenant_id=tenant_id, user_id=user_id, lock=lock):
        raise ResourceNotFoundError("Attachment thread not found")


async def ingest_chat_media(
    *, tenant_id: int, thread_id: str, user_id: int, filename: str, data: bytes, mime_type: str | None = None
) -> dict:
    from apps.shared.media_processing.service import MediaProcessingService

    if not data or len(data) > MAX_UPLOAD_BYTES:
        raise ValidationError("Attachment is empty or exceeds the size limit")
    async with app_db_session() as db:
        await require_attachment_thread(db, tenant_id=tenant_id, thread_id=thread_id, user_id=user_id, lock=True)
        asset = await MediaProcessingService(db).ingest_original(
            tenant_id, thread_id, user_id, filename, data, mime_type
        )
        return _part_from_asset(asset).model_dump(mode="json", exclude_none=True)


def _part_from_asset(asset) -> MediaPart:
    return MediaPart(type=asset.kind, media_id=UUID(str(asset.id)), filename=asset.filename, mime_type=asset.mime_type)


async def resolve_pending_media(db: AsyncSession, *, user: UserDTO, thread_id: str, part: MediaPartInput) -> MediaPart:
    from apps.shared.media_processing.service import MediaProcessingService

    asset = await MediaProcessingService(db).get(user.tenant_id, thread_id, str(part.media_id))
    if asset is None or asset.created_by != user.id:
        raise ResourceNotFoundError("Attachment not found")
    if asset.pinned_message_id is not None:
        raise ValidationError("Attachment already belongs to another message")
    if asset.kind != part.type:
        raise ValidationError("Attachment type does not match the uploaded file")
    return _part_from_asset(asset)


async def pin_chat_media(
    db: AsyncSession, *, user: UserDTO, thread_id: str, media_ids: tuple[str, ...], message_id: str
) -> None:
    from apps.shared.media_processing.service import MediaProcessingService

    await MediaProcessingService(db).pin(user.tenant_id, thread_id, user.id, media_ids, message_id)


def human_may_read_asset(asset: MediaAsset, *, user_id: int) -> bool:
    """Thread ownership must be checked separately."""
    if asset.pinned_message_id is not None:
        return True
    return asset.created_by == user_id


async def authorize_human_media_read(
    db: AsyncSession, service, user: UserDTO, thread_id: str, media_id: UUID
) -> MediaAsset:
    await require_attachment_thread(db, tenant_id=user.tenant_id, thread_id=thread_id, user_id=user.id)
    asset = await service.get(user.tenant_id, thread_id, str(media_id))
    if asset is None or not human_may_read_asset(asset, user_id=user.id):
        raise ResourceNotFoundError("Attachment not found")
    return asset


async def read_chat_media(*, user: UserDTO, thread_id: str, media_id: UUID) -> tuple[MediaPart, bytes]:
    from apps.shared.media_processing.service import MediaProcessingService

    async with app_db_session() as db:
        service = MediaProcessingService(db)
        asset = await authorize_human_media_read(db, service, user, thread_id, media_id)
    try:
        data = await service.read(asset)
    except FileNotFoundError as exc:
        raise ResourceNotFoundError("Attachment not found") from exc
    return _part_from_asset(asset), data


async def store_audio_transcript(
    *, tenant_id: int, user_id: int, thread_id: str, message_id: str, media_id: UUID, transcript: str
) -> None:
    """Make a bounded transcript available to history without replaying the tool run."""
    async with app_db_session() as db:
        repo = MainMessageRepository(db)
        row = await repo.lock_owned_human(
            tenant_id=tenant_id, user_id=user_id, thread_id=thread_id, message_id=message_id
        )
        if row is None:
            return
        parts = stored_content_parts(row.message_metadata)
        if not parts:
            return
        changed = False
        for part in parts:
            if (
                isinstance(part, MediaPart)
                and part.type == "audio"
                and part.media_id == media_id
                and part.status == "ready"
                and part.transcript is None
            ):
                part.transcript = transcript[:32_000]
                changed = True
        if changed:
            await repo.update_message_metadata(
                row,
                {
                    **(row.message_metadata or {}),
                    "content_parts": [part.model_dump(mode="json", exclude_none=True) for part in parts],
                },
            )
