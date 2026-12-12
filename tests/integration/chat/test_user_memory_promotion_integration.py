"""PostgreSQL invariants for memory writes from overlapping rollups."""

import asyncio
from uuid import uuid4

import pytest

from apps.shared.infra.db.models import UserMemoryItem
from apps.tenant_app_service.user_memory.domain import MemoryKind, content_hash
from apps.tenant_app_service.user_memory.dtos import UserMemoryCandidate
from apps.tenant_app_service.user_memory.repository import UserMemoryRepository
from apps.tenant_app_service.user_memory.services import UserMemoryService

pytestmark = [pytest.mark.integration, pytest.mark.asyncio]


async def test_conflicting_insert_skips_only_the_duplicate(pg_async_db_session, sample_tenant_user_thread):
    _, tenant_id, user_id = sample_tenant_user_thread
    repo = UserMemoryRepository(pg_async_db_session, tenant_id)

    async def insert(content: str) -> bool:
        return await repo.insert_if_absent(
            user_id=user_id,
            kind="preference",
            content=content,
            content_hash=content_hash(content),
            confidence=0.9,
            structured=None,
            source={},
        )

    assert await insert("Use short labels")
    assert not await insert("USE  SHORT LABELS.")
    assert await insert("Use metric units")
    assert await repo.count_active(user_id) == 2


@pytest.mark.parametrize("same_content", [True, False])
async def test_concurrent_rollups_respect_the_last_protected_slot(committed_chat_setup, same_content):
    sessions = committed_chat_setup["session_local"]
    tenant_id = committed_chat_setup["tenant_id"]
    user_id = committed_chat_setup["owner_id"]
    async with sessions.begin() as db:
        for _ in range(149):
            content = f"Sample constraint {uuid4().hex}"
            db.add(
                UserMemoryItem(
                    tenant_id=tenant_id,
                    user_id=user_id,
                    kind="guardrail",
                    content=content,
                    content_hash=content_hash(content),
                    confidence=1.0,
                )
            )

    async def promote(content: str) -> int:
        async with sessions.begin() as db:
            return await UserMemoryService(db, tenant_id).promote_candidates(
                user_id=user_id,
                candidates=[UserMemoryCandidate(kind=MemoryKind.GUARDRAIL, content=content, confidence=1.0)],
                source={},
            )

    first = "Confirm the display units"
    second = first.upper() if same_content else "Check the date range"
    counts = await asyncio.gather(promote(first), promote(second))
    assert sorted(counts) == [0, 1]
    async with sessions() as db:
        items = await UserMemoryService(db, tenant_id).list_active_items(user_id)
        assert len(items) == 150
        assert sum(item.content in {first, second} for item in items) == 1
