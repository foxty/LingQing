"""Additions, deduplication and eviction during memory promotion."""

from datetime import UTC, datetime
from unittest.mock import AsyncMock, MagicMock

import pytest

from apps.shared.common.domain.memory import MemoryEvidenceScope, MemoryKind, MemoryStatus
from apps.tenant_app_service.user_memory.domain import (
    AddMemory,
    MemorySource,
    content_hash,
)
from apps.tenant_app_service.user_memory.services import UserMemoryService


async def _add(service, kind, content, confidence, scope=MemoryEvidenceScope.EXPLICIT_DURABLE):
    stats = await service.apply_memory_changes(
        user_id=10,
        changes=[
            AddMemory(
                kind=kind,
                content=content,
                confidence=confidence,
                evidence_turn=1,
                evidence_scope=scope,
            )
        ],
        snapshot={},
        sources_by_turn={
            1: MemorySource(trigger_message_id="test_msg", evidence_at=datetime.now(UTC), thread_id="test_thread")
        },
    )
    return stats.applied


@pytest.mark.asyncio
@pytest.mark.parametrize(("kind", "confidence"), [(MemoryKind.PREFERENCE, 0.64), (MemoryKind.FACT, 0.74)])
async def test_promote_skips_low_confidence(kind, confidence):
    service = UserMemoryService(MagicMock(), tenant_id=1)
    service._repo = AsyncMock()

    applied = await _add(service, kind, "Prefer terse answers", confidence)
    assert applied == 0
    service._repo.insert_if_absent.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize("scope", [MemoryEvidenceScope.TEMPORARY, MemoryEvidenceScope.UNCLEAR])
async def test_skips_non_durable_scope_even_with_high_confidence(scope):
    service = UserMemoryService(MagicMock(), tenant_id=1)
    service._repo = AsyncMock()
    assert await _add(service, MemoryKind.PREFERENCE, "Use short labels for this chart only", 1, scope) == 0
    service._repo.insert_if_absent.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize("scope", [MemoryEvidenceScope.EXPLICIT_DURABLE, MemoryEvidenceScope.INFERRED_DURABLE])
async def test_promote_inserts_high_confidence_candidate(scope):
    service = UserMemoryService(MagicMock(), tenant_id=1)
    service._repo = AsyncMock(tenant_id=1)
    service._repo.list_by_hash.return_value = []
    service._repo.count_active.return_value = 0
    service._repo.insert_if_absent.return_value = True

    inserted = await _add(service, MemoryKind.GUARDRAIL, "Check units before converting", 0.92, scope)
    assert inserted == 1
    service._repo.insert_if_absent.assert_awaited_once()
    fields = service._repo.insert_if_absent.await_args.kwargs
    assert fields["kind"] == MemoryKind.GUARDRAIL.value
    assert fields["confidence"] == 0.92
    assert fields["source"].trigger_message_id == "test_msg"
    assert fields["source"].evidence_at is not None


@pytest.mark.asyncio
async def test_promote_checks_normalized_hash_before_inserting():
    service = UserMemoryService(MagicMock(), tenant_id=1)
    service._repo = AsyncMock()
    prior = MagicMock()
    prior.can_restore.return_value = False
    service._repo.list_by_hash.return_value = [prior]

    inserted = await _add(service, MemoryKind.PREFERENCE, "  USE  Green for all charts. ", 0.9)

    assert inserted == 0
    assert service._repo.list_by_hash.await_args.args == (10, content_hash("use green for all charts"))
    service._repo.insert_if_absent.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize("added", [True, False])
async def test_promotion_evicts_only_if_the_insert_succeeds(added):
    service = UserMemoryService(MagicMock(), tenant_id=1)
    service._repo = AsyncMock(tenant_id=1)
    service._repo.list_by_hash.return_value = []
    service._repo.count_active.return_value = 150
    service._repo.list_active_for_user.return_value = [
        MagicMock(id=42, kind=MemoryKind.FACT, protected=False, updated_at=datetime.now(UTC))
    ]
    service._repo.insert_if_absent.return_value = added

    count = await _add(service, MemoryKind.PREFERENCE, "Use compact plots", 0.9)

    assert count == int(added)
    if added:
        service._repo.set_inactive.assert_awaited_once_with(10, 42, status=MemoryStatus.EVICTED)
    else:
        service._repo.set_inactive.assert_not_awaited()
