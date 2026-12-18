"""Unit tests for cumulative thread-summary watermark rules."""

import asyncio
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock

import pytest


@pytest.fixture(autouse=True)
def _noop_pg_rollup_distributed_lock(monkeypatch):
    """Unit tests use AsyncMock DB sessions; avoid real psycopg connections for rollup locks."""

    @asynccontextmanager
    async def _fake_pg_distributed_lock(*_args, **_kwargs):
        yield None

    monkeypatch.setattr(
        "apps.tenant_app_service.chat.thread_rollup_lock.pg_distributed_lock",
        _fake_pg_distributed_lock,
    )

from apps.shared.common.domain.memory import MemoryEvidenceScope, MemoryKind
from apps.tenant_app_service.agents.context.derive.extraction_dtos import (
    MemoryExtractionResult,
    ThreadOperationalPlaybookExtraction,
)
from apps.tenant_app_service.agents.context.derive.memory_budget import THREAD_SUMMARY_MIN_AGED_TURNS
from apps.tenant_app_service.chat.domain import (
    ThreadMainMessageDomain,
    aged_out_uncovered_turns,
    context_pair_turns,
    human_trigger_is_strictly_after,
    sort_timeline_trigger_anchored,
)
from apps.tenant_app_service.chat.thread_memory_rollup_manager import (
    ThreadMemoryRollupManager,
    should_write_thread_summary_delta,
)
from apps.tenant_app_service.user_memory.domain import AddMemory, MemorySource


def _human(message_id: str, row_id: int) -> ThreadMainMessageDomain:
    stamp = datetime(2024, 1, 1, tzinfo=timezone.utc)
    return ThreadMainMessageDomain(
        id=row_id,
        message_id=message_id,
        thread_id="thread-1",
        type="human",
        content=f"ask {message_id}",
        timestamp=stamp,
        created_at=stamp,
    )


def _ai(message_id: str, trigger: str, row_id: int) -> ThreadMainMessageDomain:
    stamp = datetime(2024, 1, 1, tzinfo=timezone.utc)
    return ThreadMainMessageDomain(
        id=row_id,
        message_id=message_id,
        thread_id="thread-1",
        type="ai",
        content=f"answer {message_id}",
        timestamp=stamp,
        agent_id=1,
        trigger_message_id=trigger,
        agent_run_id=f"run-{trigger}",
        created_at=stamp,
    )


def _pairs(count: int) -> list[ThreadMainMessageDomain]:
    rows: list[ThreadMainMessageDomain] = []
    for index in range(count):
        human_id = f"h{index}"
        rows.append(_human(human_id, index * 2 + 1))
        rows.append(_ai(f"a{index}", human_id, index * 2 + 2))
    return sort_timeline_trigger_anchored(rows)


def test_human_trigger_is_strictly_after_orders_main_timeline():
    rows = _pairs(6)
    assert human_trigger_is_strictly_after(rows, candidate_trigger_message_id="h3", baseline_trigger_message_id="h1")
    assert not human_trigger_is_strictly_after(
        rows, candidate_trigger_message_id="h1", baseline_trigger_message_id="h3"
    )
    assert human_trigger_is_strictly_after(rows, candidate_trigger_message_id="h0", baseline_trigger_message_id=None)


def test_aged_out_skips_reserved_tail_and_pairs_already_covered():
    rows = _pairs(6)
    delta = aged_out_uncovered_turns(
        rows,
        reserve_tail=4,
        through_trigger_message_id=None,
    )
    assert [turn[0].message_id for turn in delta] == ["h0", "h1"]

    covered = aged_out_uncovered_turns(
        rows,
        reserve_tail=4,
        through_trigger_message_id="h1",
    )
    assert covered == []


def test_just_finished_pair_stays_in_the_tail():
    rows = _pairs(5)
    delta = aged_out_uncovered_turns(
        rows,
        reserve_tail=4,
        through_trigger_message_id="h0",
    )
    assert delta == []


def test_context_keeps_tail_even_when_watermark_covers_it():
    turns = []
    rows = _pairs(6)
    current: list[ThreadMainMessageDomain] = []
    for row in rows:
        if row.type == "human" and current:
            turns.append(current)
            current = []
        current.append(row)
    turns.append(current)

    kept = context_pair_turns(
        turns,
        through_trigger_message_id="h5",
        reserve_tail=4,
    )
    assert [turn[0].message_id for turn in kept] == ["h2", "h3", "h4", "h5"]


def test_context_keeps_unsummarized_pairs_between_watermark_and_tail():
    turns = []
    rows = _pairs(6)
    current: list[ThreadMainMessageDomain] = []
    for row in rows:
        if row.type == "human" and current:
            turns.append(current)
            current = []
        current.append(row)
    turns.append(current)

    kept = context_pair_turns(
        turns,
        through_trigger_message_id="h0",
        reserve_tail=2,
    )
    assert [turn[0].message_id for turn in kept] == ["h1", "h2", "h3", "h4", "h5"]


def _manager() -> ThreadMemoryRollupManager:
    db = AsyncMock()
    db.scalar.return_value = MagicMock(summary_count=0, user_id=10)
    manager = ThreadMemoryRollupManager(db, tenant_id=1)
    manager.user_memory = AsyncMock()
    manager.user_memory.snapshot_for_extraction.return_value = {}
    manager.main_repo = AsyncMock()
    manager.repo = AsyncMock()
    manager.repo.get_recent_summaries.return_value = []
    manager.repo.get_latest_version.return_value = 0
    manager.run_summary_repo = AsyncMock()
    manager.run_summary_repo.get_for_run.return_value = None
    manager.run_message_repo = AsyncMock()
    manager.run_message_repo.list_for_run.return_value = []
    manager.run_repo = AsyncMock()

    async def _closed_runs(thread_id: str, trigger_ids: list[str]):
        return {
            trigger: [MagicMock(status="completed", id=f"run-{trigger}", agent_id=1)]
            for trigger in trigger_ids
        }

    manager.run_repo.list_for_triggers = AsyncMock(side_effect=_closed_runs)
    extraction = MemoryExtractionResult(
        thread=ThreadOperationalPlaybookExtraction(narrative="status"),
        user_memory_changes=[],
    )

    async def _extract_rollup(*_args, turn_blocks=None, **_kwargs):
        n = len(turn_blocks or [])
        return extraction, n

    manager._extract_rollup_memory = AsyncMock(side_effect=_extract_rollup)
    return manager


@pytest.mark.asyncio
async def test_manager_does_not_summarize_while_every_pair_is_in_the_tail():
    manager = _manager()
    manager.main_repo.list_for_thread.return_value = _pairs(4)

    created = await manager.check_and_create_if_needed("thread-1")

    assert created is None
    manager._extract_rollup_memory.assert_not_called()


@pytest.mark.asyncio
async def test_manager_defers_when_only_one_pair_has_aged_out():
    manager = _manager()
    manager.main_repo.list_for_thread.return_value = _pairs(7)

    created = await manager.check_and_create_if_needed("thread-1")

    assert created is None
    manager._extract_rollup_memory.assert_not_called()


@pytest.mark.asyncio
async def test_manager_skips_write_when_thread_memory_extractor_fails():
    manager = _manager()
    manager.main_repo.list_for_thread.return_value = _pairs(10)
    manager._extract_rollup_memory.side_effect = RuntimeError("extractor unavailable")

    created = await manager.check_and_create_if_needed("thread-1")

    assert created is None
    manager.repo.create.assert_not_called()


@pytest.mark.asyncio
async def test_manager_does_not_promote_when_thread_memory_returns_empty():
    manager = _manager()
    manager.main_repo.list_for_thread.return_value = _pairs(10)
    manager._extract_rollup_memory = AsyncMock(return_value=(None, 0))

    created = await manager.check_and_create_if_needed("thread-1")

    assert created is None
    manager.repo.create.assert_not_called()


@pytest.mark.asyncio
async def test_manager_saves_thread_memory_snapshot():
    manager = _manager()
    manager.main_repo.list_for_thread.return_value = _pairs(10)

    created = await manager.check_and_create_if_needed("thread-1")

    assert created is not None
    manager._extract_rollup_memory.assert_awaited_once()
    saved = manager.repo.create.await_args.args[0]
    assert saved.through_trigger_message_id == "h5"
    assert saved.operational_playbook["narrative"] == "status"
    manager.db.commit.assert_awaited()


@pytest.mark.asyncio
async def test_rollup_stores_thread_playbook_and_anchors_evidence_to_numbered_turns():
    manager = _manager()
    manager.main_repo.list_for_thread.return_value = _pairs(10)
    extraction = MemoryExtractionResult.model_validate(
        {
            "thread": {
                "narrative": "status",
                "goals": ["Prepare sample charts"],
                "constraints": [
                    {"kind": "guardrail", "content": " Use sample data ", "confidence": 0.9},
                    {"kind": "guardrail", "content": " ", "confidence": 0.8},
                ],
            },
            "user_memory_changes": [
                {
                    "action": "add",
                    "kind": "preference",
                    "content": "Use compact charts",
                    "confidence": 0.9,
                    "evidence_turn": 1,
                    "evidence_scope": "explicit_durable",
                }
            ],
        }
    )

    async def _extract_playbook(*_args, turn_blocks=None, **_kwargs):
        return extraction, len(turn_blocks or [])

    manager._extract_rollup_memory = AsyncMock(side_effect=_extract_playbook)

    created = await manager.check_and_create_if_needed("thread-1")

    assert created is not None
    assert created.operational_playbook["goals"] == ["Prepare sample charts"]
    assert created.operational_playbook["constraints"] == [
        {"kind": "guardrail", "content": "Use sample data", "confidence": 0.9},
    ]
    manager.user_memory.snapshot_for_extraction.assert_awaited_once_with(10)
    manager.user_memory.apply_memory_changes.assert_awaited_once()
    args = manager.user_memory.apply_memory_changes.await_args.kwargs
    assert args["user_id"] == 10
    assert args["changes"] == [
        AddMemory(
            kind=MemoryKind.PREFERENCE,
            content="Use compact charts",
            confidence=0.9,
            evidence_turn=1,
            evidence_scope=MemoryEvidenceScope.EXPLICIT_DURABLE,
        )
    ]
    assert args["sources_by_turn"] == {
        index: MemorySource(
            thread_id="thread-1",
            thread_summary_version=1,
            extractor_version=4,
            trigger_message_id=message_id,
            evidence_at=datetime(2024, 1, 1, tzinfo=timezone.utc),
        )
        for index, message_id in enumerate(["h0", "h1", "h2", "h3", "h4", "h5"], 1)
    }


@pytest.mark.asyncio
async def test_manager_skips_stale_write_when_latest_watermark_moved_ahead():
    manager = _manager()
    manager.main_repo.list_for_thread.return_value = _pairs(10)
    previous = MagicMock(
        version=1,
        through_trigger_message_id="h0",
        user_learning_through_trigger_message_id=None,
        operational_playbook={"narrative": "prior", "schema_version": 1, "sections": {}},
    )
    newer = MagicMock(
        version=2,
        through_trigger_message_id="h4",
        user_learning_through_trigger_message_id="h4",
        operational_playbook={"narrative": "prior", "schema_version": 1, "sections": {}},
    )
    manager.repo.get_recent_summaries.side_effect = [[previous], [newer]]

    async def _partial_extract(*_args, turn_blocks=None, **_kwargs):
        return (
            MemoryExtractionResult(
                thread=ThreadOperationalPlaybookExtraction(narrative="status"),
                user_memory_changes=[],
            ),
            1,
        )

    manager._extract_rollup_memory = AsyncMock(side_effect=_partial_extract)

    created = await manager.check_and_create_if_needed("thread-1")

    assert created is None
    manager.repo.create.assert_not_called()


@pytest.mark.asyncio
async def test_concurrent_rollups_serialize_to_one_extract():
    manager = _manager()
    manager.main_repo.list_for_thread.return_value = _pairs(10)
    committed: list[MagicMock] = []
    entered = 0

    async def _get_recent(_thread_id: str, limit: int = 1):
        return committed[:limit]

    async def _create(row):
        committed.insert(0, row)
        return row

    manager.repo.get_recent_summaries = AsyncMock(side_effect=_get_recent)
    manager.repo.create = AsyncMock(side_effect=_create)
    manager.repo.get_latest_version = AsyncMock(side_effect=lambda _tid: committed[0].version if committed else 0)

    async def _slow_extract(*_args, turn_blocks=None, **_kwargs):
        nonlocal entered
        entered += 1
        await asyncio.sleep(0.05)
        return (
            MemoryExtractionResult(
                thread=ThreadOperationalPlaybookExtraction(narrative="status"),
                user_memory_changes=[],
            ),
            len(turn_blocks or []),
        )

    manager._extract_rollup_memory = AsyncMock(side_effect=_slow_extract)

    first, second = await asyncio.gather(
        manager.check_and_create_if_needed("thread-1"),
        manager.check_and_create_if_needed("thread-1"),
    )

    assert first is not None
    assert second is None
    assert entered == 1
    assert manager.repo.create.await_count == 1


def test_should_write_batches_at_min_aged_turns():
    rows = _pairs(10)
    delta = aged_out_uncovered_turns(rows, reserve_tail=4, through_trigger_message_id=None)
    assert len(delta) >= THREAD_SUMMARY_MIN_AGED_TURNS
    write, reason = should_write_thread_summary_delta(
        delta=delta,
        previous_thread_memory=None,
    )
    assert write is True
    assert reason == "batch_threshold"


def test_should_defer_until_batch_threshold():
    rows = _pairs(7)
    delta = aged_out_uncovered_turns(rows, reserve_tail=4, through_trigger_message_id=None)
    assert len(delta) == 3
    write, reason = should_write_thread_summary_delta(
        delta=delta,
        previous_thread_memory="short prior status",
    )
    assert write is False
    assert reason == "defer_batch"


def test_should_write_when_summary_exceeds_max_tokens(monkeypatch):
    rows = _pairs(7)
    delta = aged_out_uncovered_turns(rows, reserve_tail=4, through_trigger_message_id=None)
    assert len(delta) == 3

    monkeypatch.setattr(
        "apps.tenant_app_service.chat.thread_memory_rollup_manager.count_tokens",
        lambda messages: 3000,
    )
    write, reason = should_write_thread_summary_delta(
        delta=delta,
        previous_thread_memory="bloated prior status",
    )
    assert write is True
    assert reason == "summary_over_max"