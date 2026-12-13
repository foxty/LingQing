"""PostgreSQL invariants for memory writes from overlapping rollups."""

import asyncio
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest

from apps.shared.common.domain.memory import MemoryEvidenceScope, MemoryKind, MemoryStatus
from apps.shared.infra.db.models import UserMemoryItem
from apps.tenant_app_service.user_memory.domain import (
    MAX_ACTIVE_ITEMS,
    AddMemory,
    InvalidateMemory,
    MemorySource,
    SupersedeMemory,
    content_hash,
)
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
            source=MemorySource(),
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
        for index in range(149):
            content = f"Sample constraint {uuid4().hex}"
            db.add(
                UserMemoryItem(
                    tenant_id=tenant_id,
                    user_id=user_id,
                    kind="guardrail" if index else "preference",
                    source=None if index else {"user_corrected": True},
                    content=content,
                    content_hash=content_hash(content),
                    confidence=1.0,
                )
            )

    async def promote(content: str) -> int:
        async with sessions.begin() as db:
            service = UserMemoryService(db, tenant_id)
            return await service.apply_memory_changes(
                user_id=user_id,
                changes=[
                    AddMemory(
                        kind=MemoryKind.GUARDRAIL,
                        content=content,
                        confidence=1.0,
                        evidence_turn=1,
                        evidence_scope=MemoryEvidenceScope.EXPLICIT_DURABLE,
                    )
                ],
                snapshot=await service.snapshot_for_extraction(user_id),
                sources_by_turn={1: MemorySource(trigger_message_id="test_turn", evidence_at=datetime.now(UTC))},
            )

    first = "Confirm the display units"
    second = first.upper() if same_content else "Check the date range"
    counts = await asyncio.gather(promote(first), promote(second))
    assert sorted(counts) == [0, 1]
    async with sessions() as db:
        items = await UserMemoryService(db, tenant_id).list_active_items(user_id)
        assert len(items) == 150
        assert sum(item.content in {first, second} for item in items) == 1


@pytest.mark.parametrize("mutation", ["edit", "delete", "supersede"])
async def test_stale_extractor_cannot_overwrite_a_concurrent_change(committed_chat_setup, mutation):
    sessions = committed_chat_setup["session_local"]
    tenant_id = committed_chat_setup["tenant_id"]
    user_id = committed_chat_setup["owner_id"]
    original = "Use purple labels"
    revised = "Use orange labels"
    stamp = datetime.now(UTC)
    async with sessions.begin() as db:
        row = UserMemoryItem(
            tenant_id=tenant_id,
            user_id=user_id,
            kind="preference",
            content=original,
            content_hash=content_hash(original),
            confidence=1.0,
            source={"evidence_at": stamp.isoformat()},
        )
        db.add(row)
        await db.flush()
        item_id = row.id

    async with sessions.begin() as reader:
        service = UserMemoryService(reader, tenant_id)
        cached = await reader.get(UserMemoryItem, item_id)
        snapshot = await service.snapshot_for_extraction(user_id)
        async with sessions.begin() as writer:
            other = UserMemoryService(writer, tenant_id)
            if mutation == "edit":
                await other.edit_item(user_id, item_id, content=revised)
            elif mutation == "delete":
                assert await other.delete_item(user_id, item_id)
            else:
                replacement = SupersedeMemory(
                    target_id=item_id,
                    kind=MemoryKind.PREFERENCE,
                    content=revised,
                    confidence=1,
                    evidence_turn=1,
                    evidence_scope=MemoryEvidenceScope.EXPLICIT_DURABLE,
                )
                assert (
                    await other.apply_memory_changes(
                        user_id=user_id,
                        changes=[replacement],
                        snapshot=snapshot,
                        sources_by_turn={
                            1: MemorySource(trigger_message_id="second", evidence_at=stamp + timedelta(seconds=2))
                        },
                    )
                    == 1
                )
        assert cached.content == original
        proposal = InvalidateMemory(
            target_id=item_id,
            evidence_turn=1,
            confidence=1,
            evidence_scope=MemoryEvidenceScope.EXPLICIT_DURABLE,
        )
        assert (
            await service.apply_memory_changes(
                user_id=user_id,
                changes=[proposal],
                snapshot=snapshot,
                sources_by_turn={1: MemorySource(trigger_message_id="third", evidence_at=stamp + timedelta(seconds=3))},
            )
            == 0
        )
        if mutation == "supersede":
            # Even with a fresh snapshot, older evidence from another thread cannot win.
            assert (
                await service.apply_memory_changes(
                    user_id=user_id,
                    changes=[proposal],
                    snapshot=await service.snapshot_for_extraction(user_id),
                    sources_by_turn={
                        1: MemorySource(trigger_message_id="first", evidence_at=stamp + timedelta(seconds=1))
                    },
                )
                == 0
            )
    async with sessions() as db:
        active = await UserMemoryService(db, tenant_id).list_active_items(user_id)
        assert [item.content for item in active] == ([] if mutation == "delete" else [revised])


async def _apply(service, user_id, change, stamp, snapshot=None):
    return await service.apply_memory_changes(
        user_id=user_id,
        changes=[change],
        snapshot=snapshot if snapshot is not None else await service.snapshot_for_extraction(user_id),
        sources_by_turn={
            1: MemorySource(
                trigger_message_id=str(uuid4()), evidence_at=stamp, thread_id="test_thread", extractor_version=3
            )
        },
    )


def _proposal(content, *, target=None, scope=MemoryEvidenceScope.EXPLICIT_DURABLE):
    fields = dict(
        kind=MemoryKind.PREFERENCE,
        content=content,
        evidence_turn=1,
        evidence_scope=scope,
        confidence=0.98,
    )
    if target:
        return SupersedeMemory(target_id=target, **fields)
    return AddMemory(**fields)


async def test_capacity_rejects_lower_priority_and_erases_evicted_payload(
    pg_async_db_session, sample_tenant_user_thread, monkeypatch
):
    _, tenant_id, user_id = sample_tenant_user_thread
    monkeypatch.setattr("apps.tenant_app_service.user_memory.services.MAX_ACTIVE_ITEMS", 1)
    service = UserMemoryService(pg_async_db_session, tenant_id)
    stamp = datetime.now(UTC)
    original = "Use compact headings"
    assert await _apply(service, user_id, _proposal(original), stamp) == 1
    [item_id] = await service.snapshot_for_extraction(user_id)
    fact = AddMemory(
        kind=MemoryKind.FACT,
        content="Sample workspace uses UTC",
        confidence=1,
        evidence_turn=1,
        evidence_scope=MemoryEvidenceScope.EXPLICIT_DURABLE,
    )
    assert await _apply(service, user_id, fact, stamp) == 0
    assert list(await service.snapshot_for_extraction(user_id)) == [item_id]
    assert await _apply(service, user_id, _proposal("Use metric units"), stamp) == 1
    row = await pg_async_db_session.get(UserMemoryItem, item_id, populate_existing=True)
    assert row.status == MemoryStatus.EVICTED
    assert row.content == "" and row.structured is None and row.source is None
    assert row.content_hash == content_hash(original)
    assert await _apply(service, user_id, _proposal(original), stamp + timedelta(seconds=1)) == 1


async def test_revisions_require_a_visible_id_within_the_current_tenant_and_user(
    pg_async_db_session, sample_tenant_user_thread
):
    _, tenant_id, user_id = sample_tenant_user_thread
    owner = UserMemoryService(pg_async_db_session, tenant_id)
    stamp = datetime.now(UTC)
    assert await _apply(owner, user_id, _proposal("Use compact labels"), stamp) == 1
    snapshot = await owner.snapshot_for_extraction(user_id)
    [item_id] = snapshot
    change = _proposal("Use detailed labels", target=item_id)
    newer = stamp + timedelta(seconds=1)
    assert await _apply(owner, user_id, change, newer, {}) == 0
    assert await _apply(owner, user_id + 1, change, newer, snapshot) == 0
    other = UserMemoryService(pg_async_db_session, tenant_id + 1)
    assert await _apply(other, user_id, change, newer, snapshot) == 0
    assert await owner.snapshot_for_extraction(user_id) == snapshot


async def test_restoration_requires_new_explicit_evidence_and_never_undoes_deletion(
    pg_async_db_session, sample_tenant_user_thread
):
    _, tenant_id, user_id = sample_tenant_user_thread
    service = UserMemoryService(pg_async_db_session, tenant_id)
    stamp = datetime.now(UTC)
    tick = timedelta(seconds=1)
    preference = "Always use compact labels"
    assert await _apply(service, user_id, _proposal(preference), stamp) == 1
    [item] = await service.list_active_items(user_id)
    withdrawal = InvalidateMemory(
        target_id=item.id,
        evidence_turn=1,
        evidence_scope=MemoryEvidenceScope.EXPLICIT_DURABLE,
        confidence=1,
    )
    assert await _apply(service, user_id, withdrawal, stamp + tick) == 1
    assert await _apply(service, user_id, _proposal(preference), stamp) == 0
    assert (
        await _apply(
            service, user_id, _proposal(preference, scope=MemoryEvidenceScope.INFERRED_DURABLE), stamp + 2 * tick
        )
        == 0
    )
    assert await _apply(service, user_id, _proposal(preference), stamp + 3 * tick) == 1
    [restored] = await service.list_active_items(user_id)
    assert await service.delete_item(user_id, restored.id)
    assert await _apply(service, user_id, _proposal(preference), stamp + 4 * tick) == 0
    assert await service.list_active_items(user_id) == []


async def test_replacement_can_reverse_at_capacity_but_not_overwrite_a_duplicate(
    pg_async_db_session, sample_tenant_user_thread
):
    _, tenant_id, user_id = sample_tenant_user_thread
    service = UserMemoryService(pg_async_db_session, tenant_id)
    stamp = datetime.now(UTC)
    tick = timedelta(seconds=1)
    for index in range(MAX_ACTIVE_ITEMS - 1):
        content = f"Example preference {index}"
        pg_async_db_session.add(
            UserMemoryItem(
                tenant_id=tenant_id,
                user_id=user_id,
                kind="preference",
                content=content,
                content_hash=content_hash(content),
                confidence=1,
            )
        )
    await pg_async_db_session.flush()
    original = "Default currency is USD"
    alternative = "Default currency is EUR"
    assert await _apply(service, user_id, _proposal(original), stamp) == 1
    before = {item.id: item.content for item in await service.list_active_items(user_id)}
    assert len(before) == MAX_ACTIVE_ITEMS
    item_id = next(key for key, text in before.items() if text == original)
    assert await _apply(service, user_id, _proposal(alternative, target=item_id), stamp + tick) == 1
    assert await _apply(service, user_id, _proposal("Example preference 0", target=item_id), stamp + 2 * tick) == 0
    assert await _apply(service, user_id, _proposal(original, target=item_id), stamp + 3 * tick) == 1
    assert {item.id: item.content for item in await service.list_active_items(user_id)} == before


@pytest.mark.parametrize("newest_first", [True, False])
async def test_two_rollups_read_the_same_version_and_newer_explicit_replacement_wins(
    committed_chat_setup, newest_first
):
    sessions = committed_chat_setup["session_local"]
    tenant_id = committed_chat_setup["tenant_id"]
    user_id = committed_chat_setup["owner_id"]
    stamp = datetime.now(UTC)
    async with sessions.begin() as db:
        service = UserMemoryService(db, tenant_id)
        assert await _apply(service, user_id, _proposal("Use square labels"), stamp) == 1
        snapshot = await service.snapshot_for_extraction(user_id)

    [item_id] = snapshot
    changes = ["Use round labels", "Use triangular labels"]
    for index in [1, 0] if newest_first else [0, 1]:
        async with sessions.begin() as db:
            service = UserMemoryService(db, tenant_id)
            await _apply(
                service,
                user_id,
                _proposal(changes[index], target=item_id),
                stamp + timedelta(seconds=index + 1),
                snapshot,
            )
    async with sessions() as db:
        [item] = await UserMemoryService(db, tenant_id).list_active_items(user_id)
        assert item.content == changes[1]
