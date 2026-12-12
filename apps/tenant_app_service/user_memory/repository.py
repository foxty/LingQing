"""Persistence for user_memories."""

from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import case, func, select, text, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from apps.shared.infra.db.models import UserMemoryItem
from apps.tenant_app_service.user_memory.domain import PRIORITY_BY_KIND, MemoryStatus


def _kind_priority_expr():
    return case(
        *[(UserMemoryItem.kind == kind.value, priority) for kind, priority in PRIORITY_BY_KIND.items()],
        else_=0.0,
    )


class UserMemoryRepository:
    def __init__(self, db: AsyncSession, tenant_id: int) -> None:
        self.db = db
        self.tenant_id = tenant_id

    async def lock_user_writes(self, user_id: int) -> None:
        """Serialize memory mutations even when the user has no rows to lock yet."""
        await self.db.execute(select(func.pg_advisory_xact_lock(self.tenant_id, user_id)))

    async def count_active(self, user_id: int) -> int:
        stmt = (
            select(func.count(UserMemoryItem.id))
            .where(UserMemoryItem.tenant_id == self.tenant_id)
            .where(UserMemoryItem.user_id == user_id)
            .where(UserMemoryItem.status == MemoryStatus.ACTIVE.value)
        )
        result = await self.db.execute(stmt)
        return int(result.scalar_one())

    async def get_active_by_hash(self, user_id: int, content_hash: str) -> UserMemoryItem | None:
        stmt = (
            select(UserMemoryItem)
            .where(UserMemoryItem.tenant_id == self.tenant_id)
            .where(UserMemoryItem.user_id == user_id)
            .where(UserMemoryItem.content_hash == content_hash)
            .where(UserMemoryItem.status == MemoryStatus.ACTIVE.value)
            .limit(1)
        )
        result = await self.db.execute(stmt)
        return result.scalar_one_or_none()

    async def blocks_auto_promotion(self, user_id: int, content_hash: str) -> bool:
        """Check active duplicates and text explicitly removed or replaced by the user."""
        stmt = (
            select(UserMemoryItem.id)
            .where(UserMemoryItem.tenant_id == self.tenant_id)
            .where(UserMemoryItem.user_id == user_id)
            .where(UserMemoryItem.content_hash == content_hash)
            .where(
                UserMemoryItem.status.in_(
                    [MemoryStatus.ACTIVE.value, MemoryStatus.DELETED.value, MemoryStatus.SUPERSEDED.value]
                )
            )
            .limit(1)
        )
        return (await self.db.execute(stmt)).scalar_one_or_none() is not None

    async def list_active_for_user(self, user_id: int) -> list[UserMemoryItem]:
        stmt = (
            select(UserMemoryItem)
            .where(UserMemoryItem.tenant_id == self.tenant_id)
            .where(UserMemoryItem.user_id == user_id)
            .where(UserMemoryItem.status == MemoryStatus.ACTIVE.value)
            .order_by(UserMemoryItem.updated_at.desc(), UserMemoryItem.id.desc())
        )
        result = await self.db.execute(stmt)
        return list(result.scalars().all())

    async def get_by_id(self, user_id: int, item_id: int, *, for_update: bool = False) -> UserMemoryItem | None:
        stmt = (
            select(UserMemoryItem)
            .where(UserMemoryItem.tenant_id == self.tenant_id)
            .where(UserMemoryItem.user_id == user_id)
            .where(UserMemoryItem.id == item_id)
        )
        if for_update:
            stmt = stmt.with_for_update()
        result = await self.db.execute(stmt)
        return result.scalar_one_or_none()

    async def update_content(self, row: UserMemoryItem, *, content: str, digest: str, source: dict) -> None:
        if digest != row.content_hash:
            # Only the old digest is needed to prevent re-learning the replaced text.
            self.db.add(
                UserMemoryItem(
                    tenant_id=self.tenant_id,
                    user_id=row.user_id,
                    kind=row.kind,
                    content="",
                    content_hash=row.content_hash,
                    confidence=0.0,
                    status=MemoryStatus.SUPERSEDED.value,
                )
            )
        row.content = content
        row.content_hash = digest
        row.structured = None
        row.source = source
        row.updated_at = datetime.now(UTC)
        await self.db.flush()

    async def insert_if_absent(
        self,
        *,
        user_id: int,
        kind: str,
        content: str,
        content_hash: str,
        structured: dict | None,
        confidence: float,
        source: dict,
    ) -> bool:
        """Skip an active duplicate without aborting the surrounding summary transaction."""
        stmt = (
            pg_insert(UserMemoryItem)
            .values(
                tenant_id=self.tenant_id,
                user_id=user_id,
                kind=kind,
                content=content,
                content_hash=content_hash,
                structured=structured,
                confidence=confidence,
                source=source,
                status=MemoryStatus.ACTIVE.value,
            )
            .on_conflict_do_nothing(
                index_elements=["tenant_id", "user_id", "content_hash"],
                index_where=text("status = 'active'"),
            )
            .returning(UserMemoryItem.id)
        )
        return (await self.db.execute(stmt)).scalar_one_or_none() is not None

    async def set_inactive(self, user_id: int, item_id: int, *, status: MemoryStatus) -> None:
        await self.db.execute(
            update(UserMemoryItem)
            .where(UserMemoryItem.tenant_id == self.tenant_id)
            .where(UserMemoryItem.user_id == user_id)
            .where(UserMemoryItem.id == item_id)
            .where(UserMemoryItem.status == MemoryStatus.ACTIVE.value)
            .values(status=status.value, updated_at=datetime.now(UTC))
        )

    async def lowest_priority_evictable(self, user_id: int, limit: int) -> list[UserMemoryItem]:
        stmt = (
            select(UserMemoryItem)
            .where(UserMemoryItem.tenant_id == self.tenant_id)
            .where(UserMemoryItem.user_id == user_id)
            .where(UserMemoryItem.status == MemoryStatus.ACTIVE.value)
            .where(UserMemoryItem.kind.notin_(["guardrail", "anti_pattern"]))
            .order_by(_kind_priority_expr().asc(), UserMemoryItem.updated_at.asc(), UserMemoryItem.id.asc())
            .limit(limit)
        )
        result = await self.db.execute(stmt)
        return list(result.scalars().all())
