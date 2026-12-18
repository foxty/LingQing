"""Session-scoped user memory use cases."""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, replace

from sqlalchemy.ext.asyncio import AsyncSession

from apps.shared.common.domain.memory import MemoryEvidenceScope, MemoryKind, MemoryStatus
from apps.shared.common.exceptions import DuplicateResourceError, ResourceNotFoundError, ValidationError
from apps.shared.common.token_estimate import estimate_text_tokens
from apps.shared.infra.logging import get_logger
from apps.tenant_app_service.user_memory.domain import (
    MAX_ACTIVE_ITEMS,
    MIN_INVALIDATION_CONFIDENCE,
    SAFEGUARD_KINDS,
    AddMemory,
    InvalidateMemory,
    MemorySource,
    ReinforceMemory,
    SupersedeMemory,
    UserMemory,
    UserMemoryChange,
    content_hash,
    eviction_candidates,
    min_promotion_confidence,
    priority_for_kind,
)
from apps.tenant_app_service.user_memory.dtos import UserMemoryItemDTO
from apps.tenant_app_service.user_memory.promotion_stats import MemoryPromotionStats
from apps.tenant_app_service.user_memory.prompt_format import format_user_learned_memory_for_prompt
from apps.tenant_app_service.user_memory.repository import UserMemoryRepository
from apps.tenant_app_service.user_memory.structured import MemoryReinforcement, UserMemoryStructured

logger = get_logger(__name__)


@dataclass(frozen=True)
class _AddMemoryOutcome:
    added: bool
    evicted_ids: tuple[int, ...] = ()
    skip_reason: str | None = None


@dataclass(frozen=True)
class _PromotionBatch:
    snapshot: dict[int, UserMemory]
    revision_targets: Counter[int]
    replacement_hashes: frozenset[str]


def _rollup_change_preflight(change: UserMemoryChange, source: MemorySource | None) -> str | None:
    if not source or not source.trigger_message_id or source.evidence_at is None:
        return "missing_or_invalid_turn"
    if not change.has_durable_evidence:
        return "not_durable_scope"
    return None


def _explicit_source_preflight(source: MemorySource) -> str | None:
    if not source.trigger_message_id or source.evidence_at is None:
        return "missing_source"
    return None


def _record_add_outcome(stats: MemoryPromotionStats, outcome: _AddMemoryOutcome) -> None:
    if outcome.added:
        stats.added += 1
        stats.evicted += len(outcome.evicted_ids)
    elif outcome.skip_reason:
        stats.skip(outcome.skip_reason)


def _record_revision_outcome(stats: MemoryPromotionStats, outcome: str) -> None:
    if outcome == "superseded":
        stats.superseded += 1
    elif outcome == "invalidated":
        stats.invalidated += 1
    else:
        stats.skip(outcome)


_DEFAULT_PROMPT_TOKEN_BUDGET = 800
_MAX_ITEMS_PER_PROMPT = 20


class UserMemoryService:
    def __init__(self, db: AsyncSession, tenant_id: int) -> None:
        self._repo = UserMemoryRepository(db, tenant_id)

    async def get_active_memory(self, user_id: int, item_id: int) -> UserMemory | None:
        return await self._repo.get_by_id(user_id, item_id)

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

        def _confirmation_count(row: UserMemory) -> int:
            if isinstance(row, UserMemory):
                return row.structured_payload().confirmation_count
            return UserMemoryStructured.from_storage(getattr(row, "structured", None)).confirmation_count

        def _rank_key(row: UserMemory) -> tuple:
            confidence = float(getattr(row, "confidence", 0.0) or 0.0)
            updated_at = getattr(row, "updated_at", None)
            updated_stamp = updated_at.timestamp() if updated_at is not None else 0.0
            return (
                row.kind not in SAFEGUARD_KINDS,
                -_confirmation_count(row),
                -priority_for_kind(row.kind),
                -confidence,
                -updated_stamp,
                -row.id,
            )

        ranked = sorted(rows, key=_rank_key)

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
        log_context: str | None = None,
    ) -> MemoryPromotionStats:
        """Check turn references, durability and the current locked memory versions."""
        stats = MemoryPromotionStats(proposed=len(changes))
        if not changes:
            return stats
        batch = _PromotionBatch(
            snapshot=snapshot,
            revision_targets=Counter(change.target_id for change in changes if not isinstance(change, AddMemory)),
            replacement_hashes=frozenset(
                content_hash(change.content) for change in changes if isinstance(change, SupersedeMemory)
            ),
        )
        await self._repo.lock_user_writes(user_id)
        for change in sorted(changes, key=lambda item: isinstance(item, AddMemory)):
            source = sources_by_turn.get(change.evidence_turn)
            if skip := _rollup_change_preflight(change, source):
                stats.skip(skip)
                continue
            await self._apply_promotion_change(user_id, change, source, batch, stats)
        self._log_promotion_stats(user_id, stats, log_context)
        return stats

    async def _apply_promotion_change(
        self,
        user_id: int,
        change: UserMemoryChange,
        source: MemorySource,
        batch: _PromotionBatch,
        stats: MemoryPromotionStats,
    ) -> None:
        if isinstance(change, ReinforceMemory):
            outcome = await self._reinforce_memory(user_id, change, source, snapshot=batch.snapshot)
            if outcome == "reinforced":
                stats.reinforced += 1
            else:
                stats.skip(outcome)
            return
        if isinstance(change, AddMemory):
            if content_hash(change.content) in batch.replacement_hashes:
                stats.skip("supersede_pair_add")
                return
            _record_add_outcome(stats, await self._add_memory(user_id, change, source))
            return
        if isinstance(change, (SupersedeMemory, InvalidateMemory)):
            target = batch.snapshot.get(change.target_id)
            if not target or target.id != change.target_id or batch.revision_targets[change.target_id] != 1:
                stats.skip("invalid_revision_target")
                return
            _record_revision_outcome(stats, await self._revise_memory(user_id, target, change, source))
            return
        stats.skip("unsupported_action")

    def _log_promotion_stats(
        self,
        user_id: int,
        stats: MemoryPromotionStats,
        log_context: str | None,
    ) -> None:
        if stats.proposed or stats.applied or stats.evicted or stats.skipped:
            logger.info(
                "User memory promotion user_id=%s%s: %s",
                user_id,
                f" {log_context}" if log_context else "",
                stats.log_line(),
            )

    async def apply_explicit_memory_change(
        self,
        user_id: int,
        change: UserMemoryChange,
        *,
        source: MemorySource,
    ) -> MemoryPromotionStats:
        """Commit a direct remember/forget action from the main agent tool (no turn index)."""
        stats = MemoryPromotionStats(proposed=1)
        if skip := _explicit_source_preflight(source):
            stats.skip(skip)
            return stats
        if isinstance(change, AddMemory):
            if change.confidence < min_promotion_confidence(change.kind):
                stats.skip("low_confidence")
                return stats
            if change.evidence_scope not in (
                MemoryEvidenceScope.EXPLICIT_DURABLE,
                MemoryEvidenceScope.INFERRED_DURABLE,
            ):
                stats.skip("not_durable_scope")
                return stats
        await self._repo.lock_user_writes(user_id)
        if isinstance(change, AddMemory):
            _record_add_outcome(stats, await self._add_memory(user_id, change, source))
            return stats
        if isinstance(change, InvalidateMemory):
            if change.confidence < MIN_INVALIDATION_CONFIDENCE:
                stats.skip("low_confidence")
                return stats
            target = await self._repo.get_by_id(user_id, change.target_id, for_update=True)
            if target is None or target.protected:
                stats.skip("invalid_revision_target")
                return stats
            await self._repo.set_inactive(user_id, target.id, status=MemoryStatus.INVALIDATED, source=source)
            stats.invalidated += 1
            return stats
        if isinstance(change, SupersedeMemory):
            target = await self._repo.get_by_id(user_id, change.target_id, for_update=True)
            if target is None or target.protected:
                stats.skip("invalid_revision_target")
                return stats
            _record_revision_outcome(stats, await self._revise_memory(user_id, target, change, source))
            return stats
        stats.skip("unsupported_action")
        return stats

    async def _reinforce_memory(
        self,
        user_id: int,
        change: ReinforceMemory,
        source: MemorySource,
        *,
        snapshot: dict[int, UserMemory],
    ) -> str:
        target = snapshot.get(change.target_id)
        if not target or target.protected:
            return "invalid_revision_target"
        row = await self._repo.get_by_id(user_id, target.id, for_update=True)
        if row is None or source.evidence_at is None:
            return "revision_row_missing"
        if row.status != MemoryStatus.ACTIVE:
            return "revision_policy_blocked"
        payload = row.structured_payload()
        prior = payload.reinforcement or MemoryReinforcement()
        thread_ids = set(prior.thread_ids)
        if source.thread_id:
            thread_ids.add(source.thread_id)
        updated = UserMemoryStructured(
            reinforcement=MemoryReinforcement(
                confirmation_count=prior.confirmation_count + 1,
                last_confirmed_at=source.evidence_at,
                thread_ids=tuple(sorted(thread_ids)),
            )
        )
        structured = updated.to_storage()
        assert structured is not None
        new_confidence = min(1.0, max(row.confidence, change.confidence))
        await self._repo.reinforce_active(
            user_id,
            row,
            structured=structured,
            confidence=new_confidence,
            source=source,
        )
        return "reinforced"

    async def _revise_memory(
        self, user_id: int, target: UserMemory, change: SupersedeMemory | InvalidateMemory, source: MemorySource
    ) -> str:
        row = await self._repo.get_by_id(user_id, target.id, for_update=True)
        if row is None or source.evidence_at is None:
            return "revision_row_missing"
        if not row.can_revise(
            snapshot=target,
            evidence_at=source.evidence_at,
            confidence=change.confidence,
            replacement_kind=change.kind if isinstance(change, SupersedeMemory) else None,
        ):
            return "revision_policy_blocked"
        if isinstance(change, InvalidateMemory):
            await self._repo.set_inactive(user_id, row.id, status=MemoryStatus.INVALIDATED, source=source)
            return "invalidated"
        digest = await self._eligible_digest(user_id, change, source)
        if digest is None:
            return "revision_duplicate_hash"
        await self._repo.update_content(
            user_id,
            row,
            content=change.content.strip(),
            digest=digest,
            source=source,
            confidence=change.confidence,
        )
        return "superseded"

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

    async def _add_memory(self, user_id: int, change: AddMemory, source: MemorySource) -> _AddMemoryOutcome:
        if change.confidence < min_promotion_confidence(change.kind):
            return _AddMemoryOutcome(added=False, skip_reason="low_confidence")
        digest = await self._eligible_digest(user_id, change, source)
        if digest is None:
            return _AddMemoryOutcome(added=False, skip_reason="duplicate_or_deleted_hash")
        overflow = await self._repo.count_active(user_id) + 1 - MAX_ACTIVE_ITEMS
        victims: list[int] = []
        if overflow > 0:
            rows = await self._repo.list_active_for_user(user_id)
            victims = eviction_candidates(rows, overflow, incoming_kind=change.kind)
            if len(victims) < overflow:
                return _AddMemoryOutcome(added=False, skip_reason="capacity_rejected")
        added = await self._repo.insert_if_absent(
            user_id=user_id,
            kind=change.kind.value,
            content=change.content.strip(),
            confidence=change.confidence,
            content_hash=digest,
            source=source,
        )
        if not added:
            return _AddMemoryOutcome(added=False, skip_reason="duplicate_active_hash")
        for victim_id in victims:
            await self._repo.set_inactive(user_id, victim_id, status=MemoryStatus.EVICTED)
        return _AddMemoryOutcome(added=True, evicted_ids=tuple(victims))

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
