"""User memory lifecycle, evidence, and retention policy."""

from __future__ import annotations

import hashlib
import re
import unicodedata
from dataclasses import dataclass
from datetime import datetime
from typing import TYPE_CHECKING

from apps.shared.common.domain.memory import MemoryEvidenceScope, MemoryKind, MemoryStatus

if TYPE_CHECKING:
    from apps.tenant_app_service.user_memory.structured import UserMemoryStructured

_WHITESPACE_RE = re.compile(r"\s+")
MAX_ACTIVE_ITEMS = 150
MIN_PROMOTION_CONFIDENCE = 0.65
MIN_FACT_CONFIDENCE = 0.75
MIN_REPLACEMENT_CONFIDENCE = 0.90
MIN_INVALIDATION_CONFIDENCE = 0.95


SAFEGUARD_KINDS = frozenset({MemoryKind.GUARDRAIL, MemoryKind.ANTI_PATTERN})


def min_promotion_confidence(kind: MemoryKind) -> float:
    return MIN_FACT_CONFIDENCE if kind == MemoryKind.FACT else MIN_PROMOTION_CONFIDENCE


@dataclass(frozen=True, kw_only=True)
class _MemoryChange:
    evidence_turn: int
    evidence_scope: MemoryEvidenceScope
    confidence: float

    @property
    def has_durable_evidence(self) -> bool:
        return self.evidence_scope == MemoryEvidenceScope.EXPLICIT_DURABLE or (
            isinstance(self, AddMemory) and self.evidence_scope == MemoryEvidenceScope.INFERRED_DURABLE
        )


@dataclass(frozen=True, kw_only=True)
class AddMemory(_MemoryChange):
    kind: MemoryKind
    content: str


@dataclass(frozen=True, kw_only=True)
class SupersedeMemory(_MemoryChange):
    target_id: int
    kind: MemoryKind
    content: str


@dataclass(frozen=True, kw_only=True)
class InvalidateMemory(_MemoryChange):
    target_id: int


@dataclass(frozen=True, kw_only=True)
class ReinforceMemory(_MemoryChange):
    target_id: int


UserMemoryChange = AddMemory | SupersedeMemory | InvalidateMemory | ReinforceMemory


@dataclass(frozen=True, kw_only=True)
class MemorySource:
    thread_id: str | None = None
    thread_summary_version: int | None = None
    run_id: str | None = None
    trigger_message_id: str | None = None
    extractor_version: int | None = None
    evidence_at: datetime | None = None
    user_corrected: bool = False
    superseded_item_id: int | None = None

    @classmethod
    def from_storage(cls, data: dict | None) -> MemorySource:
        data = data or {}
        stamp = data.get("evidence_at")
        try:
            timestamp = datetime.fromisoformat(stamp) if stamp else None
        except (TypeError, ValueError):
            timestamp = None
        return cls(
            thread_id=data.get("thread_id"),
            thread_summary_version=data.get("thread_summary_version"),
            run_id=data.get("run_id"),
            trigger_message_id=data.get("trigger_message_id"),
            extractor_version=data.get("extractor_version"),
            evidence_at=timestamp if timestamp and timestamp.tzinfo else None,
            user_corrected=bool(data.get("user_corrected")),
            superseded_item_id=data.get("superseded_item_id"),
        )

    def to_storage(self) -> dict:
        data = {
            "thread_id": self.thread_id,
            "thread_summary_version": self.thread_summary_version,
            "run_id": self.run_id,
            "trigger_message_id": self.trigger_message_id,
            "extractor_version": self.extractor_version,
            "evidence_at": self.evidence_at.isoformat() if self.evidence_at else None,
            "user_corrected": self.user_corrected or None,
            "superseded_item_id": self.superseded_item_id,
        }
        return {key: value for key, value in data.items() if value is not None}


@dataclass(frozen=True, kw_only=True)
class UserMemory:
    """A user's memory at a particular revision."""

    id: int
    kind: MemoryKind
    content: str
    content_hash: str
    confidence: float
    status: MemoryStatus
    created_at: datetime
    updated_at: datetime
    source: MemorySource
    structured: dict | None = None

    @property
    def protected(self) -> bool:
        return self.kind == MemoryKind.GUARDRAIL or self.source.user_corrected

    def structured_payload(self) -> UserMemoryStructured:
        from apps.tenant_app_service.user_memory.structured import UserMemoryStructured

        return UserMemoryStructured.from_storage(self.structured)

    def retirement_source(self, replacement: MemorySource) -> MemorySource | None:
        """Manual edits permanently block relearning; only automatic replacements can be reversed."""
        if replacement.user_corrected:
            return None
        return MemorySource(evidence_at=replacement.evidence_at, superseded_item_id=self.id)

    def can_revise(
        self, *, snapshot: UserMemory, evidence_at: datetime, confidence: float, replacement_kind: MemoryKind | None
    ) -> bool:
        if self.status != MemoryStatus.ACTIVE or snapshot.status != MemoryStatus.ACTIVE:
            return False
        if self.protected or snapshot.protected or self.id != snapshot.id or self.kind != snapshot.kind:
            return False
        if evidence_at <= (self.source.evidence_at or self.updated_at):
            return False
        if replacement_kind is None:
            # A retraction can only refer to the precise memory version that was seen.
            return self == snapshot and confidence >= MIN_INVALIDATION_CONFIDENCE
        # A newer explicit replacement can follow another automatic replacement of
        # this same item. Never rebase over an unknown or manually edited version.
        if self != snapshot and self.source.evidence_at is None:
            return False
        return replacement_kind == self.kind and confidence >= MIN_REPLACEMENT_CONFIDENCE

    def can_restore(self, change: AddMemory | SupersedeMemory, *, evidence_at: datetime) -> bool:
        if self.kind != change.kind or change.evidence_scope != MemoryEvidenceScope.EXPLICIT_DURABLE:
            return False
        if change.confidence < MIN_REPLACEMENT_CONFIDENCE or self.source.user_corrected:
            return False
        if not self.source.evidence_at or evidence_at <= self.source.evidence_at:
            return False
        if self.status == MemoryStatus.SUPERSEDED:
            return isinstance(change, SupersedeMemory) and self.source.superseded_item_id == change.target_id
        return self.status == MemoryStatus.INVALIDATED


def eviction_candidates(items: list[UserMemory], count: int, *, incoming_kind: MemoryKind) -> list[int]:
    """The incoming item wins ties on recency, but cannot displace a higher priority memory."""
    incoming_priority = priority_for_kind(incoming_kind)
    eligible = (item for item in items if not item.protected and priority_for_kind(item.kind) <= incoming_priority)
    ranked = sorted(eligible, key=lambda item: (priority_for_kind(item.kind), item.updated_at, item.id))
    return [item.id for item in ranked[:count]]


# Prompt selection and eviction ranking derived from kind (not stored per row).
PRIORITY_BY_KIND: dict[MemoryKind, float] = {
    MemoryKind.GUARDRAIL: 1.0,
    MemoryKind.ANTI_PATTERN: 0.95,
    MemoryKind.PREFERENCE: 0.7,
    MemoryKind.PLAYBOOK: 0.65,
    MemoryKind.FACT: 0.6,
}


def priority_for_kind(kind: MemoryKind | str) -> float:
    return PRIORITY_BY_KIND[kind if isinstance(kind, MemoryKind) else MemoryKind(kind)]


def normalize_memory_content(content: str) -> str:
    text = unicodedata.normalize("NFKC", content.strip().lower())
    text = _WHITESPACE_RE.sub(" ", text)
    return text.rstrip(".")


def content_hash(content: str) -> str:
    normalized = normalize_memory_content(content)
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()
