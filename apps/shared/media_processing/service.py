"""Thread-scoped originals and lazy extraction for chat attachments."""

from __future__ import annotations

import asyncio
import hashlib
from collections.abc import Iterable
from datetime import UTC, datetime, timedelta
from uuid import uuid4

from sqlalchemy.ext.asyncio import AsyncSession

from apps.config import EnvConfig
from apps.shared.common.exceptions import ResourceNotFoundError, ValidationError
from apps.shared.infra.db.models import MediaAsset
from apps.shared.infra.db.session import app_db_session
from apps.shared.infra.logging import get_logger
from apps.shared.infra.storage.factory import get_object_store
from apps.shared.infra.storage.object_store import ObjectStore
from apps.shared.media_processing.authorized_ref import AuthorizedMediaRef
from apps.shared.media_processing.domain import (
    PROCESSING_STATUS_COMPLETED,
    PROCESSING_STATUS_FAILED,
    PROCESSING_STATUS_PENDING,
    PROCESSING_STATUS_UPLOADING,
    MediaProcessingError,
    ProcessingMode,
    resolve_processing_mode,
)
from apps.shared.media_processing.dtos import ProcessedMediaArtifact
from apps.shared.media_processing.pipeline import ProcessingPipeline
from apps.shared.media_processing.repository import MediaAssetRepository
from apps.shared.media_processing.validation import normalize_media_id, original_object_key, validate_upload

logger = get_logger(__name__)


def _is_available(asset: MediaAsset) -> bool:
    if (
        asset.active_thread_id != asset.thread_id
        or asset.cleanup_retry_at is not None
        or asset.processing_status == PROCESSING_STATUS_UPLOADING
    ):
        return False
    expires_at = asset.expires_at
    if expires_at is not None and expires_at.tzinfo is None:
        expires_at = expires_at.replace(tzinfo=UTC)
    return asset.pinned_message_id is not None or (expires_at is not None and expires_at > datetime.now(UTC))


def checked_storage_key(asset: MediaAsset) -> str:
    """Do not trust a stored ref to redirect reads or deletes to a different object."""
    expected = original_object_key(asset.tenant_id, asset.thread_id, asset.id, asset.filename)
    if asset.storage_ref != expected:
        raise ValidationError("Invalid media storage reference")
    return expected


class MediaProcessingService:
    """Session-scoped operations; callers authorize thread access and own commit/rollback."""

    def __init__(self, db: AsyncSession, *, storage: ObjectStore | None = None):
        self.db = db
        self._repository = MediaAssetRepository(db)
        self._storage = storage

    @property
    def storage(self) -> ObjectStore:
        if self._storage is None:
            self._storage = get_object_store()
        return self._storage

    async def stage_upload(
        self,
        tenant_id: int,
        thread_id: str,
        user_id: int,
        filename: str,
        data: bytes,
        mime_type: str | None = None,
    ) -> MediaAsset:
        """Validate and register a pending upload before writing any object bytes."""
        filename, media_format = await asyncio.to_thread(validate_upload, filename, data, mime_type)
        media_id = str(uuid4())
        key = original_object_key(tenant_id, thread_id, media_id, filename)
        digest = await asyncio.to_thread(lambda: hashlib.sha256(data).hexdigest())
        # Serialize with physical deletion and explicit retirement of the thread.
        if not await self._repository.lock_thread(tenant_id, thread_id):
            raise ResourceNotFoundError("Attachment thread not found")
        now = datetime.now(UTC)
        ttl = EnvConfig.CHAT_MEDIA_ORPHAN_TTL_SECONDS
        asset = MediaAsset(
            id=media_id,
            tenant_id=tenant_id,
            thread_id=thread_id,
            active_thread_id=thread_id,
            created_by=user_id,
            filename=filename,
            kind=media_format.kind,
            mime_type=media_format.mime_type,
            sha256=digest,
            storage_ref=key,
            size_bytes=len(data),
            created_at=now,
            expires_at=now + timedelta(seconds=ttl),
            processing_status=PROCESSING_STATUS_UPLOADING,
        )
        await self._repository.add(asset)
        return asset

    async def ingest_original(
        self,
        tenant_id: int,
        thread_id: str,
        user_id: int,
        filename: str,
        data: bytes,
        mime_type: str | None = None,
    ) -> MediaAsset:
        """Validate, register, and store an original in one session-scoped call."""
        staged = await self.stage_upload(tenant_id, thread_id, user_id, filename, data, mime_type)
        return await self.finish_upload(tenant_id, thread_id, staged.id, data)

    async def finish_upload(self, tenant_id: int, thread_id: str, media_id: str, data: bytes) -> MediaAsset:
        """Write a staged original; the committed registry row makes interrupted writes reclaimable."""
        asset = await self._repository.get(tenant_id, thread_id, media_id, for_update=True, uploading=True)
        if asset is None:
            raise ResourceNotFoundError("Attachment upload not found")
        key = checked_storage_key(asset)
        try:
            await self.storage.put_bytes(key, data, content_type=asset.mime_type)
        except Exception:
            # A backend may fail after partially writing the object.
            try:
                await self.storage.delete(key)
            except Exception as exc:
                logger.warning(
                    "media_ingest_compensation_failed",
                    extra={"media_id": media_id, "error_type": type(exc).__name__},
                )
            raise
        asset.processing_status = PROCESSING_STATUS_PENDING
        asset.expires_at = datetime.now(UTC) + timedelta(seconds=EnvConfig.CHAT_MEDIA_ORPHAN_TTL_SECONDS)
        await self.db.flush()
        return asset

    async def get(
        self, tenant_id: int, thread_id: str, media_id: str, *, for_update: bool = False
    ) -> MediaAsset | None:
        media_id = normalize_media_id(media_id)
        asset = await self._repository.get(tenant_id, thread_id, media_id, for_update=for_update)
        return asset if asset is not None and _is_available(asset) else None

    async def read(self, asset: MediaAsset) -> bytes:
        """Read a previously authorized and scoped asset, never a caller-provided ref."""
        if not _is_available(asset):
            raise FileNotFoundError("Attachment not found")
        return await self.storage.get_bytes(checked_storage_key(asset))

    async def pin(
        self, tenant_id: int, thread_id: str, user_id: int, media_ids: Iterable[str], message_id: str
    ) -> None:
        """Atomically pin all of the actor's uploads; only an identical re-pin is allowed."""
        ids = sorted({normalize_media_id(media_id) for media_id in media_ids})
        if not ids:
            return
        if not message_id or len(message_id) > 255:
            raise ValidationError("Invalid attachment message ID")
        assets = await self._repository.lock_for_pin(tenant_id, thread_id, user_id, ids)
        if len(assets) != len(ids) or any(not _is_available(asset) for asset in assets):
            raise ResourceNotFoundError("Attachment not found")
        if any(asset.pinned_message_id not in {None, message_id} for asset in assets):
            raise ValidationError("Attachment already belongs to another message")
        for asset in assets:
            asset.pinned_message_id = message_id
            asset.expires_at = None
        await self.db.flush()

    async def mark_thread_deleted(self, tenant_id: int, thread_id: str) -> None:
        """Retire all assets in the same transaction as thread deletion (the FK also does this)."""
        await self._repository.retire_thread(tenant_id, thread_id)

    async def get_artifact(
        self, tenant_id: int, thread_id: str, media_id: str, *, mode: ProcessingMode | None = None
    ) -> ProcessedMediaArtifact | None:
        asset = await self.get(tenant_id, thread_id, media_id)
        if asset is None:
            return None
        return _cached_artifact(asset, resolve_processing_mode(asset.kind, mode))


def _cached_artifact(asset: MediaAsset, mode: ProcessingMode) -> ProcessedMediaArtifact | None:
    entry = (asset.artifact or {}).get(mode)
    return ProcessedMediaArtifact.model_validate(entry) if entry is not None else None


async def ensure_processed(
    access: AuthorizedMediaRef,
    *,
    mode: ProcessingMode | None = None,
    pipeline: ProcessingPipeline | None = None,
    storage: ObjectStore | None = None,
) -> ProcessedMediaArtifact:
    """Return a cache hit or process without a DB session and merge the result under lock.

    Caller must grant ``access`` via chat/agent authorization first.
    """
    tenant_id, thread_id, media_id = access.tenant_id, access.thread_id, access.media_id
    async with app_db_session() as db:
        asset = await MediaProcessingService(db).get(tenant_id, thread_id, media_id)
        if asset is None:
            raise ResourceNotFoundError("Attachment not found")
        selected_mode = resolve_processing_mode(asset.kind, mode)
        cached = _cached_artifact(asset, selected_mode)
        if cached is not None:
            return cached

    try:
        data = await (storage or get_object_store()).get_bytes(checked_storage_key(asset))
    except FileNotFoundError as exc:
        raise ResourceNotFoundError("Attachment not found") from exc
    try:
        artifact = await (pipeline or ProcessingPipeline()).process(
            data=data, filename=asset.filename, mime_type=asset.mime_type, mode=selected_mode
        )
    except MediaProcessingError:
        async with app_db_session() as db:
            current = await MediaProcessingService(db).get(tenant_id, thread_id, media_id, for_update=True)
            if current is not None:
                cached = _cached_artifact(current, selected_mode)
                if cached is not None:
                    return cached
                if not current.artifact:
                    current.processing_status = PROCESSING_STATUS_FAILED
        # Failure is not a cache entry; the next request can retry.
        raise

    async with app_db_session() as db:
        current = await MediaProcessingService(db).get(tenant_id, thread_id, media_id, for_update=True)
        if current is None:
            raise ResourceNotFoundError("Attachment not found")
        cached = _cached_artifact(current, selected_mode)
        if cached is not None:
            return cached
        current.artifact = {**(current.artifact or {}), selected_mode: artifact.model_dump(mode="json")}
        current.processing_status = PROCESSING_STATUS_COMPLETED
    return artifact
