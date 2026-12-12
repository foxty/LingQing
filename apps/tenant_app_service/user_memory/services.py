"""Session-scoped user memory use cases."""

from __future__ import annotations

from sqlalchemy.ext.asyncio import AsyncSession

from apps.shared.common.exceptions import DuplicateResourceError, ResourceNotFoundError, ValidationError
from apps.shared.infra.logging import get_logger
from apps.tenant_app_service.agents.token_counter import count_tokens
from apps.tenant_app_service.user_memory.domain import (
    MemoryKind,
    MemoryStatus,
    content_hash,
    min_promotion_confidence,
    priority_for_kind,
)
from apps.tenant_app_service.user_memory.dtos import UserMemoryCandidate, UserMemoryItemDTO
from apps.tenant_app_service.user_memory.prompt_format import format_user_learned_memory_for_prompt
from apps.tenant_app_service.user_memory.repository import UserMemoryRepository

logger = get_logger(__name__)

_SAFEGUARD_KINDS = {MemoryKind.GUARDRAIL, MemoryKind.ANTI_PATTERN}
_DEFAULT_PROMPT_TOKEN_BUDGET = 800
_MAX_ITEMS_PER_PROMPT = 20
_MAX_ACTIVE_ITEMS = 150


class UserMemoryService:
    def __init__(self, db: AsyncSession, tenant_id: int) -> None:
        self._repo = UserMemoryRepository(db, tenant_id)

    async def list_active_items(self, user_id: int) -> list[UserMemoryItemDTO]:
        rows = await self._repo.list_active_for_user(user_id)
        return [self._to_dto(row) for row in rows]

    async def delete_item(self, user_id: int, item_id: int) -> bool:
        await self._repo.lock_user_writes(user_id)
        row = await self._repo.get_by_id(user_id, item_id, for_update=True)
        if row is None or row.status != MemoryStatus.ACTIVE.value:
            return False
        await self._repo.set_inactive(user_id, item_id, status=MemoryStatus.DELETED)
        return True

    async def edit_item(self, user_id: int, item_id: int, *, content: str) -> UserMemoryItemDTO:
        content = content.strip()
        if not content:
            raise ValidationError("Memory text cannot be blank")
        await self._repo.lock_user_writes(user_id)
        row = await self._repo.get_by_id(user_id, item_id, for_update=True)
        if row is None or row.status != MemoryStatus.ACTIVE.value:
            raise ResourceNotFoundError("Memory not found")
        if row.content == content:
            return self._to_dto(row)

        digest = content_hash(content)
        if digest != row.content_hash and await self._repo.get_active_by_hash(user_id, digest) is not None:
            raise DuplicateResourceError("This memory already exists")

        source = {**(row.source or {}), "user_corrected": True}
        await self._repo.update_content(row, content=content, digest=digest, source=source)
        return self._to_dto(row)

    async def render_prompt_markdown(self, user_id: int, *, budget_tokens: int | None = None) -> str:
        """Fit whole active memories into the prompt, prioritizing safeguards then kind priority."""
        budget = _DEFAULT_PROMPT_TOKEN_BUDGET if budget_tokens is None else budget_tokens
        rows = await self._repo.list_active_for_user(user_id)
        ranked = sorted(
            rows,
            key=lambda row: (row.kind not in _SAFEGUARD_KINDS, -priority_for_kind(row.kind), -row.id),
        )

        selected: list[tuple[MemoryKind, str]] = []
        seen: set[str] = set()
        markdown = ""
        skipped_for_budget = 0
        for row in ranked:
            kind = MemoryKind(row.kind)
            # Safeguards are exempt from the item cap, but still have to fit the token budget.
            if kind not in _SAFEGUARD_KINDS and len(selected) >= _MAX_ITEMS_PER_PROMPT:
                break
            content = row.content
            if content in seen or not content.strip():
                continue
            candidate = format_user_learned_memory_for_prompt([*selected, (kind, content)])
            if count_tokens([], system_prompt=candidate) > budget:
                skipped_for_budget += 1
                continue
            markdown = candidate
            selected.append((kind, content))
            seen.add(content)

        if skipped_for_budget:
            logger.debug("Omitted %s whole user memories from prompt due to its token budget", skipped_for_budget)
        return markdown

    async def promote_candidates(
        self,
        *,
        user_id: int,
        candidates: list[UserMemoryCandidate],
        source: dict,
    ) -> int:
        if not candidates:
            return 0
        await self._repo.lock_user_writes(user_id)
        inserted = 0
        for candidate in candidates:
            if not candidate.promote:
                continue
            kind = candidate.kind
            if candidate.confidence < min_promotion_confidence(kind):
                continue
            if not candidate.content.strip():
                continue

            digest = content_hash(candidate.content)
            if await self._repo.blocks_auto_promotion(user_id, digest):
                continue

            overflow = await self._repo.count_active(user_id) + 1 - _MAX_ACTIVE_ITEMS
            victims = []
            if overflow > 0:
                victims = await self._repo.lowest_priority_evictable(user_id, overflow)
                if len(victims) < overflow:
                    # Protected memories occupy every available slot.
                    break

            added = await self._repo.insert_if_absent(
                user_id=user_id,
                kind=kind.value,
                content=candidate.content.strip(),
                structured=candidate.structured.model_dump() if candidate.structured else None,
                confidence=candidate.confidence,
                content_hash=digest,
                source=source,
            )
            if not added:
                continue
            for victim in victims:
                await self._repo.set_inactive(user_id, victim.id, status=MemoryStatus.EVICTED)
            inserted += 1

        if inserted:
            logger.info(
                "Promoted %s user memory item(s) for user_id=%s tenant_id=%s",
                inserted,
                user_id,
                self._repo.tenant_id,
            )
        return inserted

    @staticmethod
    def _to_dto(row) -> UserMemoryItemDTO:
        return UserMemoryItemDTO(
            id=row.id,
            kind=MemoryKind(row.kind),
            content=row.content,
            structured=row.structured,
            confidence=row.confidence,
            status=row.status,
            source=row.source,
            created_at=row.created_at,
            updated_at=row.updated_at,
        )
