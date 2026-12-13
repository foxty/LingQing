"""Unit tests for user memory domain helpers."""

from dataclasses import replace
from datetime import UTC, datetime, timedelta

import pytest

from apps.shared.common.domain.memory import MemoryKind, MemoryStatus
from apps.tenant_app_service.user_memory.domain import (
    MemorySource,
    UserMemory,
    content_hash,
    eviction_candidates,
    normalize_memory_content,
)


def test_normalize_memory_content_collapses_case_and_whitespace():
    assert normalize_memory_content("  Hello   World.  ") == "hello world"


def test_content_hash_stable_for_normalized_duplicates():
    a = content_hash("Prefers USD")
    b = content_hash("prefers  usd")
    assert a == b


def test_memory_kind_values():
    assert MemoryKind.GUARDRAIL.value == "guardrail"


def test_eviction_ranks_incoming_kind_then_age_and_excludes_protected_items():
    stamp = datetime.now(UTC)
    fact = UserMemory(
        id=1,
        kind=MemoryKind.FACT,
        content="Example",
        content_hash=content_hash("Example"),
        confidence=1,
        status=MemoryStatus.ACTIVE,
        source=MemorySource(),
        created_at=stamp,
        updated_at=stamp,
    )
    items = [
        replace(fact, id=2, updated_at=stamp + timedelta(seconds=1)),
        replace(fact, id=3, source=MemorySource(user_corrected=True)),
        replace(fact, id=4, kind=MemoryKind.GUARDRAIL),
        replace(fact, id=5, kind=MemoryKind.PREFERENCE),
        fact,
    ]
    assert eviction_candidates(items, 1, incoming_kind=MemoryKind.FACT) == [1]
    assert eviction_candidates(items, 3, incoming_kind=MemoryKind.PLAYBOOK) == [1, 2]
    assert eviction_candidates(items, 5, incoming_kind=MemoryKind.GUARDRAIL) == [1, 2, 5]


@pytest.mark.parametrize(
    ("kind", "replacement", "confidence", "corrected", "allowed"),
    [
        (MemoryKind.FACT, None, 0.95, False, True),
        (MemoryKind.FACT, None, 0.94, False, False),
        (MemoryKind.PREFERENCE, MemoryKind.PREFERENCE, 0.90, False, True),
        (MemoryKind.PREFERENCE, MemoryKind.PREFERENCE, 0.89, False, False),
        (MemoryKind.PREFERENCE, MemoryKind.FACT, 1, False, False),
        (MemoryKind.GUARDRAIL, None, 1, False, False),
        (MemoryKind.ANTI_PATTERN, MemoryKind.ANTI_PATTERN, 1, False, False),
        (MemoryKind.FACT, None, 1, True, False),
        (MemoryKind.FACT, MemoryKind.FACT, 1, True, False),
    ],
)
def test_revision_policy(kind, replacement, confidence, corrected, allowed):
    stamp = datetime.now(UTC)
    target = UserMemory(
        id=1,
        kind=kind,
        content="Sample",
        content_hash=content_hash("Sample"),
        status=MemoryStatus.ACTIVE,
        confidence=0.9,
        created_at=stamp,
        updated_at=stamp,
        source=MemorySource(user_corrected=corrected),
    )
    assert (
        target.can_revise(
            snapshot=target,
            evidence_at=stamp + timedelta(seconds=1),
            confidence=confidence,
            replacement_kind=replacement,
        )
        is allowed
    )


def test_turn_evidence_records_only_the_trigger_and_time():
    stamp = datetime.now(UTC)
    source = MemorySource(trigger_message_id="confirmation", evidence_at=stamp)
    assert source.to_storage() == {"trigger_message_id": "confirmation", "evidence_at": stamp.isoformat()}


def test_provenance_round_trip_and_legacy_rows():
    source = MemorySource(thread_id="test_id", thread_summary_version=2, evidence_at=datetime.now(UTC))
    assert MemorySource.from_storage(source.to_storage()) == source
    assert MemorySource.from_storage(None) == MemorySource()
    assert MemorySource.from_storage({"evidence_at": "invalid"}).evidence_at is None
    assert MemorySource.from_storage({"evidence_at": "2026-01-01"}).evidence_at is None
