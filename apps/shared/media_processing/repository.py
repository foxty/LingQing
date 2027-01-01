"""Persistence and lock ordering for the private chat media lifecycle."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime

from sqlalchemy import Select, and_, delete, func, or_, select, tuple_, update
from sqlalchemy.ext.asyncio import AsyncSession

from apps.shared.infra.db.models import ChatThread, MediaAsset
from apps.shared.media_processing.domain import PROCESSING_STATUS_UPLOADING

AssetIdentity = tuple[int, str, str]  # tenant_id, thread_id, media_id


class MediaAssetRepository:
    def __init__(self, db: AsyncSession):
        self.db = db

    @staticmethod
    def _available_assets(tenant_id: int, thread_id: str) -> Select[tuple[MediaAsset]]:
        return select(MediaAsset).where(
            MediaAsset.tenant_id == tenant_id,
            MediaAsset.thread_id == thread_id,
            MediaAsset.active_thread_id == thread_id,
            MediaAsset.cleanup_retry_at.is_(None),
            or_(MediaAsset.pinned_message_id.is_not(None), MediaAsset.expires_at > func.now()),
        )

    async def lock_thread(self, tenant_id: int, thread_id: str, *, exclusive: bool = False) -> bool:
        # Acquire the parent before touching media rows, like the database's ON DELETE SET NULL.
        statement = select(ChatThread.id).where(ChatThread.tenant_id == tenant_id, ChatThread.id == thread_id)
        if exclusive:
            statement = statement.with_for_update()
        else:
            statement = statement.with_for_update(read=True, key_share=True)
        return await self.db.scalar(statement) is not None

    async def add(self, asset: MediaAsset) -> None:
        self.db.add(asset)
        await self.db.flush()

    async def get(
        self, tenant_id: int, thread_id: str, media_id: str, *, for_update: bool, uploading: bool = False
    ) -> MediaAsset | None:
        statement = self._available_assets(tenant_id, thread_id).where(MediaAsset.id == media_id)
        statement = statement.where(
            MediaAsset.processing_status == PROCESSING_STATUS_UPLOADING
            if uploading
            else MediaAsset.processing_status != PROCESSING_STATUS_UPLOADING
        )
        if for_update:
            statement = statement.with_for_update()
        return await self.db.scalar(statement.execution_options(populate_existing=True))

    async def list_pinned_for_user(self, tenant_id: int, thread_id: str, user_id: int) -> Sequence[MediaAsset]:
        """Admitted attachments in the thread uploaded by ``user_id`` (excludes orphan uploads)."""
        result = await self.db.scalars(
            self._available_assets(tenant_id, thread_id)
            .where(
                MediaAsset.created_by == user_id,
                MediaAsset.pinned_message_id.is_not(None),
                MediaAsset.processing_status != PROCESSING_STATUS_UPLOADING,
            )
            .order_by(MediaAsset.created_at.desc(), MediaAsset.id.desc())
            .execution_options(populate_existing=True)
        )
        return result.all()

    async def lock_for_pin(
        self, tenant_id: int, thread_id: str, user_id: int, media_ids: Sequence[str]
    ) -> Sequence[MediaAsset]:
        result = await self.db.scalars(
            self._available_assets(tenant_id, thread_id)
            .where(
                MediaAsset.created_by == user_id,
                MediaAsset.id.in_(media_ids),
                MediaAsset.processing_status != PROCESSING_STATUS_UPLOADING,
            )
            .order_by(MediaAsset.id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        return result.all()

    async def retire_thread(self, tenant_id: int, thread_id: str) -> None:
        await self.lock_thread(tenant_id, thread_id, exclusive=True)
        await self.db.execute(
            update(MediaAsset)
            .where(
                MediaAsset.tenant_id == tenant_id,
                MediaAsset.thread_id == thread_id,
                MediaAsset.active_thread_id == thread_id,
            )
            .values(active_thread_id=None)
        )

    async def lock_due(self, tenant_id: int, *, now: datetime, limit: int) -> Sequence[MediaAsset]:
        result = await self.db.scalars(
            select(MediaAsset)
            .where(
                MediaAsset.tenant_id == tenant_id,
                or_(
                    MediaAsset.active_thread_id.is_(None),
                    and_(MediaAsset.pinned_message_id.is_(None), MediaAsset.expires_at <= now),
                ),
                or_(MediaAsset.cleanup_retry_at.is_(None), MediaAsset.cleanup_retry_at <= now),
            )
            .order_by(func.coalesce(MediaAsset.expires_at, MediaAsset.created_at), MediaAsset.id)
            .limit(limit)
            .with_for_update(skip_locked=True)
        )
        return result.all()

    async def delete_claimed(self, assets: Sequence[AssetIdentity], *, retry_at: datetime) -> int:
        result = await self.db.execute(
            delete(MediaAsset).where(
                tuple_(MediaAsset.tenant_id, MediaAsset.thread_id, MediaAsset.id).in_(assets),
                MediaAsset.cleanup_retry_at == retry_at,
            )
        )
        return result.rowcount
