"""User memory proposal checks and snapshot boundaries."""

from datetime import UTC, datetime
from unittest.mock import AsyncMock, MagicMock

import pytest

from apps.shared.common.domain.memory import MemoryEvidenceScope, MemoryKind
from apps.tenant_app_service.user_memory.domain import MemorySource, SupersedeMemory, UserMemory
from apps.tenant_app_service.user_memory.services import UserMemoryService

pytestmark = pytest.mark.asyncio


@pytest.fixture
def service():
    service = UserMemoryService(MagicMock(), tenant_id=1)
    service._repo = AsyncMock()
    return service


@pytest.mark.parametrize(
    ("target_id", "turn", "copies", "scope"),
    [
        (9, 1, 1, "explicit_durable"),
        (5, 2, 1, "explicit_durable"),
        (5, 1, 2, "explicit_durable"),
        (5, 1, 1, "inferred_durable"),
        (5, 1, 1, "temporary"),
        (5, 1, 1, "unclear"),
    ],
)
async def test_rejects_unknown_targets_unsupported_evidence_and_conflicting_changes(
    service, target_id, turn, copies, scope
):
    service._repo.list_active_for_user.return_value = [MagicMock(spec=UserMemory, id=5)]
    snapshot = await service.snapshot_for_extraction(10)
    change = SupersedeMemory(
        target_id=target_id,
        kind=MemoryKind.PREFERENCE,
        content="compact",
        confidence=1,
        evidence_turn=turn,
        evidence_scope=MemoryEvidenceScope(scope),
    )
    stats = await service.apply_memory_changes(
        user_id=10,
        changes=[change] * copies,
        snapshot=snapshot,
        sources_by_turn={1: MemorySource(trigger_message_id="test_msg", evidence_at=datetime.now(UTC))},
    )
    assert stats.applied == 0
    service._repo.get_by_id.assert_not_awaited()


async def test_snapshot_preserves_repository_order_and_uses_stable_ids_without_locking(service):
    first, second = MagicMock(spec=UserMemory, id=71), MagicMock(spec=UserMemory, id=4)
    service._repo.list_active_for_user.return_value = [first, second]
    snapshot = await service.snapshot_for_extraction(10)
    assert list(snapshot.items()) == [(71, first), (4, second)]
    service._repo.lock_user_writes.assert_not_awaited()
