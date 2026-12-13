"""Session-scoped user memory use cases."""

from __future__ import annotations

from collections import Counter
from dataclasses import replace

from sqlalchemy.ext.asyncio import AsyncSession

from apps.shared.common.domain.memory import MemoryKind, MemoryStatus
from apps.shared.common.exceptions import DuplicateResourceError, ResourceNotFoundError, ValidationError
from apps.shared.common.token_estimate import estimate_text_tokens
from apps.shared.infra.logging import get_logger
from apps.tenant_app_service.user_memory.domain import (
    MAX_ACTIVE_ITEMS,
    SAFEGUARD_KINDS,
    AddMemory,
    InvalidateMemory,
    MemorySource,
    SupersedeMemory,
    UserMemory,
    UserMemoryChange,
    content_hash,
    eviction_candidates,
    min_promotion_confidence,
    priority_for_kind,
)
from apps.tenant_app_service.user_memory.dtos import UserMemoryItemDTO
from apps.tenant_app_service.user_memory.prompt_format import format_user_learned_memory_for_prompt
from apps.tenant_app_service.user_memory.repository import UserMemoryRepository

logger = get_logger(__name__)

_DEFAULT_PROMPT_TOKEN_BUDGET = 800
_MAX_ITEMS_PER_PROMPT = 20


class UserMemoryService:
    def __init__(self, db: AsyncSession, tenant_id: int) -> None:
        self._repo = UserMemoryRepository(db, tenant_id)

    async def list_active_items(self, user_id: int) -> list[UserMemoryItemDTO]:
        rows = await self._repo.list_active_for_user(user_id)
        return [self._to_dto(row) for row in rows]

    async def delete_item(self, user_id: int, item_id: int) -> bool:
        await self._repo.lock_user_writes(user_id)
        row = await self._repo.get_by_id(user_id, item_id, for_update=True)
        if row is None or row.status != MemoryStatus.ACTIVE:
            return False
        await self._repo.set_inactive(user_id, item_id, status=MemoryStatus.DELETED)
        return True

    async def edit_item(self, user_id: int, item_id: int, *, content: str) -> UserMemoryItemDTO:
        content = content.strip()
        if not content:
            raise ValidationError("Memory text cannot be blank")
        await self._repo.lock_user_writes(user_id)
        row = await self._repo.get_by_id(user_id, item_id, for_update=True)
        if row is None or row.status != MemoryStatus.ACTIVE:
            raise ResourceNotFoundError("Memory not found")
        if row.content == content:
            return self._to_dto(row)

        digest = content_hash(content)
        if digest != row.content_hash and await self._repo.has_active_hash(user_id, digest):
            raise DuplicateResourceError("This memory already exists")

        source = replace(row.source, user_corrected=True)
        updated = await self._repo.update_content(
            user_id, row, content=content, digest=digest, source=source, confidence=row.confidence
        )
        return self._to_dto(updated)

    async def render_prompt_markdown(self, user_id: int, *, budget_tokens: int | None = None) -> str:
        """Fit whole active memories into the prompt, prioritizing safeguards then kind priority."""
        budget = _DEFAULT_PROMPT_TOKEN_BUDGET if budget_tokens is None else budget_tokens
        rows = await self._repo.list_active_for_user(user_id)
        ranked = sorted(
            rows,
            key=lambda row: (row.kind not in SAFEGUARD_KINDS, -priority_for_kind(row.kind), -row.id),
        )

        selected: list[tuple[MemoryKind, str]] = []
        seen: set[str] = set()
        markdown = ""
        skipped_for_budget = 0
        for row in ranked:
            kind = row.kind
            # Safeguards are exempt from the item cap, but still have to fit the token budget.
            if kind not in SAFEGUARD_KINDS and len(selected) >= _MAX_ITEMS_PER_PROMPT:
                break
            content = row.content
            if content in seen or not content.strip():
                continue
            candidate = format_user_learned_memory_for_prompt([*selected, (kind, content)])
            if estimate_text_tokens(candidate) > budget:
                skipped_for_budget += 1
                continue
            markdown = candidate
            selected.append((kind, content))
            seen.add(content)

        if skipped_for_budget:
            logger.debug("Omitted %s whole user memories from prompt due to its token budget", skipped_for_budget)
        return markdown

    async def snapshot_for_extraction(self, user_id: int) -> dict[int, UserMemory]:
        return {item.id: item for item in await self._repo.list_active_for_user(user_id)}

    async def apply_memory_changes(
        self,
        *,
        user_id: int,
        changes: list[UserMemoryChange],
        snapshot: dict[int, UserMemory],
        sources_by_turn: dict[int, MemorySource],
    ) -> int:
        """Check turn references, durability and the current locked memory versions."""
        if not changes:
            return 0
        targets = Counter(change.target_id for change in changes if not isinstance(change, AddMemory))
        replacements = {content_hash(change.content) for change in changes if isinstance(change, SupersedeMemory)}
        await self._repo.lock_user_writes(user_id)
        applied = 0
        # Reconcile existing rows before considering capacity eviction for additions.
        for change in sorted(changes, key=lambda item: isinstance(item, AddMemory)):
            source = sources_by_turn.get(change.evidence_turn)
            if not source or not source.trigger_message_id or source.evidence_at is None:
                continue
            if not change.has_durable_evidence:
                continue
            if isinstance(change, AddMemory):
                # A rejected replacement must not be retried as a separate addition.
                if content_hash(change.content) not in replacements:
                    applied += await self._add_memory(user_id, change, source)
                continue

            target = snapshot.get(change.target_id)
            if not target or target.id != change.target_id or targets[change.target_id] != 1:
                continue
            applied += await self._revise_memory(user_id, target, change, source)
        return applied

    async def _revise_memory(
        self, user_id: int, target: UserMemory, change: SupersedeMemory | InvalidateMemory, source: MemorySource
    ) -> bool:
        row = await self._repo.get_by_id(user_id, target.id, for_update=True)
        if row is None or source.evidence_at is None:
            return False
        if not row.can_revise(
            snapshot=target,
            evidence_at=source.evidence_at,
            confidence=change.confidence,
            replacement_kind=change.kind if isinstance(change, SupersedeMemory) else None,
        ):
            return False
        if isinstance(change, InvalidateMemory):
            await self._repo.set_inactive(user_id, row.id, status=MemoryStatus.INVALIDATED, source=source)
            return True
        digest = await self._eligible_digest(user_id, change, source)
        if digest is None:
            return False
        await self._repo.update_content(
            user_id,
            row,
            content=change.content.strip(),
            digest=digest,
            source=source,
            confidence=change.confidence,
        )
        return True

    async def _eligible_digest(
        self,
        user_id: int,
        change: AddMemory | SupersedeMemory,
        source: MemorySource,
    ) -> str | None:
        if not change.content.strip() or source.evidence_at is None:
            return None
        digest = content_hash(change.content)
        # A manual removal wins over any automatic history for the same content hash.
        for prior in await self._repo.list_by_hash(user_id, digest):
            if not prior.can_restore(change, evidence_at=source.evidence_at):
                return None
        return digest

    async def _add_memory(self, user_id: int, change: AddMemory, source: MemorySource) -> bool:
        if change.confidence < min_promotion_confidence(change.kind):
            return False
        digest = await self._eligible_digest(user_id, change, source)
        if digest is None:
            return False
        overflow = await self._repo.count_active(user_id) + 1 - MAX_ACTIVE_ITEMS
        victims = []
        if overflow > 0:
            rows = await self._repo.list_active_for_user(user_id)
            victims = eviction_candidates(rows, overflow, incoming_kind=change.kind)
            if len(victims) < overflow:
                return False
        added = await self._repo.insert_if_absent(
            user_id=user_id,
            kind=change.kind.value,
            content=change.content.strip(),
            confidence=change.confidence,
            content_hash=digest,
            source=source,
        )
        if added:
            for victim_id in victims:
                await self._repo.set_inactive(user_id, victim_id, status=MemoryStatus.EVICTED)
        return added

    @staticmethod
    def _to_dto(row: UserMemory) -> UserMemoryItemDTO:
        return UserMemoryItemDTO(
            id=row.id,
            kind=row.kind,
            content=row.content,
            structured=row.structured,
            confidence=row.confidence,
            status=row.status,
            source=row.source.to_storage() or None,
            created_at=row.created_at,
            updated_at=row.updated_at,
        )
