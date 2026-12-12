"""Unit tests for user memory promotion."""

from unittest.mock import AsyncMock, MagicMock

import pytest

from apps.tenant_app_service.user_memory.domain import MemoryKind, MemoryStatus, content_hash
from apps.tenant_app_service.user_memory.dtos import UserMemoryCandidate
from apps.tenant_app_service.user_memory.services import UserMemoryService


@pytest.mark.asyncio
@pytest.mark.parametrize(("kind", "confidence"), [(MemoryKind.PREFERENCE, 0.64), (MemoryKind.FACT, 0.74)])
async def test_promote_skips_low_confidence(kind, confidence):
    service = UserMemoryService(MagicMock(), tenant_id=1)
    service._repo = AsyncMock()

    inserted = await service.promote_candidates(
        user_id=10,
        candidates=[
            UserMemoryCandidate(
                kind=kind,
                content="likes terse answers",
                confidence=confidence,
            )
        ],
        source={"thread_id": "t1"},
    )
    assert inserted == 0
    service._repo.insert_if_absent.assert_not_awaited()


@pytest.mark.asyncio
async def test_promote_inserts_high_confidence_candidate():
    service = UserMemoryService(MagicMock(), tenant_id=1)
    service._repo = AsyncMock(tenant_id=1)
    service._repo.blocks_auto_promotion.return_value = False
    service._repo.count_active.return_value = 0
    service._repo.insert_if_absent.return_value = True

    inserted = await service.promote_candidates(
        user_id=10,
        candidates=[
            UserMemoryCandidate(
                kind=MemoryKind.GUARDRAIL,
                content="Never run DELETE on production schemas",
                confidence=0.92,
            )
        ],
        source={"thread_id": "test_thread_abc"},
    )
    assert inserted == 1
    service._repo.insert_if_absent.assert_awaited_once()
    fields = service._repo.insert_if_absent.await_args.kwargs
    assert fields["kind"] == MemoryKind.GUARDRAIL.value
    assert fields["confidence"] == 0.92


@pytest.mark.asyncio
async def test_promote_checks_normalized_hash_before_inserting():
    service = UserMemoryService(MagicMock(), tenant_id=1)
    service._repo = AsyncMock()
    service._repo.blocks_auto_promotion.return_value = True

    inserted = await service.promote_candidates(
        user_id=10,
        candidates=[
            UserMemoryCandidate(kind=MemoryKind.PREFERENCE, content="  USE  Green for all charts. ", confidence=0.9),
        ],
        source={"thread_id": "test_thread_abc"},
    )

    assert inserted == 0
    service._repo.blocks_auto_promotion.assert_awaited_once_with(10, content_hash("use green for all charts"))
    service._repo.insert_if_absent.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize("added", [True, False])
async def test_promotion_evicts_only_if_the_insert_succeeds(added):
    service = UserMemoryService(MagicMock(), tenant_id=1)
    service._repo = AsyncMock(tenant_id=1)
    service._repo.blocks_auto_promotion.return_value = False
    service._repo.count_active.return_value = 150
    service._repo.lowest_priority_evictable.return_value = [MagicMock(id=42)]
    service._repo.insert_if_absent.return_value = added

    count = await service.promote_candidates(
        user_id=10,
        candidates=[UserMemoryCandidate(kind=MemoryKind.PREFERENCE, content="Use compact plots", confidence=0.9)],
        source={},
    )

    assert count == int(added)
    if added:
        service._repo.set_inactive.assert_awaited_once_with(10, 42, status=MemoryStatus.EVICTED)
    else:
        service._repo.set_inactive.assert_not_awaited()
