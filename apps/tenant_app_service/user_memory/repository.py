"""Persistence for user_memories."""

from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import Update, func, null, select, text, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from apps.shared.common.domain.memory import MemoryKind, MemoryStatus
from apps.shared.infra.db.models import UserMemoryItem
from apps.tenant_app_service.user_memory.domain import MemorySource, UserMemory


def _to_domain(row: UserMemoryItem) -> UserMemory:
    return UserMemory(
        id=row.id,
        kind=MemoryKind(row.kind),
        content=row.content,
        structured=row.structured,
        confidence=row.confidence,
        status=MemoryStatus(row.status),
        content_hash=row.content_hash,
        created_at=row.created_at,
        updated_at=row.updated_at,
        source=MemorySource.from_storage(row.source),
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

    async def has_active_hash(self, user_id: int, content_hash: str) -> bool:
        stmt = (
            select(UserMemoryItem.id)
            .where(UserMemoryItem.tenant_id == self.tenant_id)
            .where(UserMemoryItem.user_id == user_id)
            .where(UserMemoryItem.content_hash == content_hash)
            .where(UserMemoryItem.status == MemoryStatus.ACTIVE.value)
            .limit(1)
        )
        return await self.db.scalar(stmt) is not None

    async def list_by_hash(self, user_id: int, content_hash: str) -> list[UserMemory]:
        stmt = (
            select(UserMemoryItem)
            .where(UserMemoryItem.tenant_id == self.tenant_id)
            .where(UserMemoryItem.user_id == user_id)
            .where(UserMemoryItem.content_hash == content_hash)
            .where(UserMemoryItem.status != MemoryStatus.EVICTED)
        )
        return [_to_domain(row) for row in await self.db.scalars(stmt.execution_options(populate_existing=True))]

    async def list_active_for_user(self, user_id: int) -> list[UserMemory]:
        stmt = (
            select(UserMemoryItem)
            .where(UserMemoryItem.tenant_id == self.tenant_id)
            .where(UserMemoryItem.user_id == user_id)
            .where(UserMemoryItem.status == MemoryStatus.ACTIVE.value)
            .order_by(UserMemoryItem.updated_at.desc(), UserMemoryItem.id.desc())
        )
        return [_to_domain(row) for row in await self.db.scalars(stmt.execution_options(populate_existing=True))]

    async def get_by_id(self, user_id: int, item_id: int, *, for_update: bool = False) -> UserMemory | None:
        stmt = (
            select(UserMemoryItem)
            .where(UserMemoryItem.tenant_id == self.tenant_id)
            .where(UserMemoryItem.user_id == user_id)
            .where(UserMemoryItem.id == item_id)
        )
        if for_update:
            # A pre-extraction snapshot may still be in this session's identity map.
            stmt = stmt.with_for_update().execution_options(populate_existing=True)
        row = await self.db.scalar(stmt)
        return _to_domain(row) if row is not None else None

    def _update_active(self, user_id: int, item_id: int) -> Update:
        return (
            update(UserMemoryItem)
            .where(UserMemoryItem.tenant_id == self.tenant_id)
            .where(UserMemoryItem.user_id == user_id)
            .where(UserMemoryItem.id == item_id)
            .where(UserMemoryItem.status == MemoryStatus.ACTIVE.value)
            .values(updated_at=datetime.now(UTC))
        )

    async def update_content(
        self,
        user_id: int,
        row: UserMemory,
        *,
        content: str,
        digest: str,
        source: MemorySource,
        confidence: float,
    ) -> UserMemory:
        if digest != row.content_hash:
            retirement = row.retirement_source(source)
            self.db.add(
                UserMemoryItem(
                    tenant_id=self.tenant_id,
                    user_id=user_id,
                    kind=row.kind,
                    content="",
                    content_hash=row.content_hash,
                    confidence=0.0,
                    status=MemoryStatus.SUPERSEDED.value,
                    source=retirement.to_storage() if retirement else None,
                )
            )
        stmt = (
            self._update_active(user_id, row.id)
            .values(
                content=content,
                content_hash=digest,
                structured=null(),
                confidence=confidence,
                source=source.to_storage(),
            )
            .returning(UserMemoryItem)
            .execution_options(populate_existing=True)
        )
        updated = (await self.db.execute(stmt)).scalar_one()
        await self.db.flush()
        return _to_domain(updated)

    async def reinforce_active(
        self,
        user_id: int,
        row: UserMemory,
        *,
        structured: dict,
        confidence: float,
        source: MemorySource,
    ) -> UserMemory:
        stmt = (
            self._update_active(user_id, row.id)
            .values(structured=structured, confidence=confidence, source=source.to_storage())
            .returning(UserMemoryItem)
            .execution_options(populate_existing=True)
        )
        updated = (await self.db.execute(stmt)).scalar_one()
        await self.db.flush()
        return _to_domain(updated)

    async def insert_if_absent(
        self,
        *,
        user_id: int,
        kind: str,
        content: str,
        content_hash: str,
        confidence: float,
        source: MemorySource,
        structured: dict | None = None,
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
                confidence=confidence,
                source=source.to_storage(),
                structured=structured,
                status=MemoryStatus.ACTIVE.value,
            )
            .on_conflict_do_nothing(
                index_elements=["tenant_id", "user_id", "content_hash"],
                index_where=text("status = 'active'"),
            )
            .returning(UserMemoryItem.id)
        )
        return (await self.db.execute(stmt)).scalar_one_or_none() is not None

    async def set_inactive(
        self, user_id: int, item_id: int, *, status: MemoryStatus, source: MemorySource | None = None
    ) -> None:
        """Erase memory text, keeping the hash and any retirement provenance required for policy."""
        await self.db.execute(
            self._update_active(user_id, item_id).values(
                status=status.value, content="", structured=null(), source=source.to_storage() if source else null()
            )
        )
