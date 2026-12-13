"""Exercise the registered memory retention job against PostgreSQL."""

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from uuid import uuid4

import pytest
from sqlalchemy import select

from apps.shared.common.domain.memory import EVICTED_MEMORY_RETENTION, MemoryKind, MemoryStatus
from apps.shared.infra.db import session
from apps.shared.infra.db.models import UserMemoryItem
from apps.shared.tasks.execution_service import ScheduledTaskExecutionService
from apps.shared.tasks.system.definitions import SYSTEM_TASK_DEFINITIONS
from apps.shared.tasks.system.jobs import cleanup
from apps.tenant_app_service.user_memory.domain import content_hash


@pytest.mark.integration
@pytest.mark.asyncio
async def test_cleanup_is_tenant_scoped_idempotent_and_preserves_relearning_guards(
    pg_async_db_session, sample_tenant_user_thread, monkeypatch
):
    db = pg_async_db_session
    _, tenant_id, user_id = sample_tenant_user_thread
    monkeypatch.setattr(cleanup, "app_db_session", session.app_db_session)
    definition = next(task for task in SYSTEM_TASK_DEFINITIONS if task.stable_key == "system.cleanup.user_memories")
    executor = ScheduledTaskExecutionService()

    async def run(owner):
        task = SimpleNamespace(
            id=1, tenant_id=owner, user_id=None, task_config={"handler_ref": definition.handler_ref}, input_params={}
        )
        result = await executor.execute_system_task(task)
        assert result.success
        return result.payload

    now = datetime.now(UTC)
    old = now - EVICTED_MEMORY_RETENTION - timedelta(days=1)
    recent = now - timedelta(days=1)

    def seed(status, updated_at=old):
        content = f"Sample assertion {uuid4().hex}"
        item = UserMemoryItem(
            tenant_id=tenant_id,
            user_id=user_id,
            kind=MemoryKind.PREFERENCE,
            content=content,
            content_hash=content_hash(content),
            confidence=0.9,
            status=status,
            source={"thread_id": "test_thread"},
            structured={"entities": ["example"]},
            updated_at=updated_at,
        )
        db.add(item)
        return item

    expired = seed(MemoryStatus.EVICTED)
    retained = seed(MemoryStatus.EVICTED, recent)
    deleted = seed(MemoryStatus.DELETED)
    active = seed(MemoryStatus.ACTIVE)
    invalidated = seed(MemoryStatus.INVALIDATED)
    superseded = seed(MemoryStatus.SUPERSEDED)
    await db.flush()
    deleted_hash = deleted.content_hash
    assert await run(tenant_id + 1) == {"outcome": "success", "purged": 0, "cleared": 0}
    assert await run(tenant_id) == {"outcome": "success", "purged": 1, "cleared": 2}
    rows = await db.scalars(
        select(UserMemoryItem).where(UserMemoryItem.tenant_id == tenant_id).execution_options(populate_existing=True)
    )
    remaining = {item.id: item for item in rows}
    assert expired.id not in remaining
    assert remaining[deleted.id].content_hash == deleted_hash
    assert remaining[retained.id].updated_at == recent
    for item in (retained, deleted):
        assert item.content == "" and item.structured is None and item.source is None
    for item in (active, invalidated, superseded):
        assert remaining[item.id].source == {"thread_id": "test_thread"}
    assert await run(tenant_id) == {"outcome": "success", "purged": 0, "cleared": 0}
