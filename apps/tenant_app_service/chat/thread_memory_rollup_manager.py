"""Roll up aged-out main-line turns into cumulative thread memory and user-memory learning."""

from __future__ import annotations

import json
from dataclasses import dataclass

from langchain_core.messages import SystemMessage
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from apps.shared.infra.db.models import ChatThread, ThreadSummary
from apps.shared.infra.llm.token_counter import count_tokens
from apps.shared.infra.logging import get_logger
from apps.tenant_app_service.agents.context.assemble.defaults import (
    DEFAULT_MAIN_TIMELINE_TURN_LIMIT,
    DEFAULT_THREAD_PLAYBOOK_MAX_TOKENS,
)
from apps.tenant_app_service.agents.context.derive.extraction_dtos import (
    MemoryChangeExtraction,
    MemoryPromptItem,
)
from apps.tenant_app_service.agents.context.derive.memory_budget import (
    THREAD_SUMMARY_EVIDENCE_TOKEN_BUDGET,
    THREAD_SUMMARY_MAX_TOKENS,
    THREAD_SUMMARY_MIN_AGED_TURNS,
    THREAD_SUMMARY_TURN_FIELD_CHARS,
)
from apps.tenant_app_service.chat.adapters import (
    thread_playbook_from_extraction,
    thread_summary_domain_to_db,
    user_memory_change_from_extraction,
    user_memory_to_prompt,
)
from apps.tenant_app_service.chat.domain import (
    ThreadMainMessageDomain,
    ThreadSummaryDomain,
    aged_out_uncovered_turns,
    filter_closed_turns,
    human_trigger_is_strictly_after,
    human_turns_between_watermarks,
    sort_timeline_trigger_anchored,
)
from apps.tenant_app_service.chat.domain.thread import MESSAGE_TYPE_AI, MESSAGE_TYPE_HUMAN
from apps.tenant_app_service.chat.domain.thread.playbook import ThreadOperationalPlaybook
from apps.tenant_app_service.chat.domain.thread.playbook_prompt import format_thread_playbook_for_prompt
from apps.tenant_app_service.chat.infrastructure.persistence import (
    AgentRunMessageRepository,
    AgentRunSummaryRepository,
    MainMessageRepository,
    ThreadSummaryRepository,
)
from apps.tenant_app_service.chat.infrastructure.persistence.agent_run_repository import AgentRunRepository
from apps.tenant_app_service.chat.thread_rollup_lock import guard_thread_memory_rollup
from apps.tenant_app_service.user_memory.domain import MemorySource, UserMemory
from apps.tenant_app_service.user_memory.services import UserMemoryService

logger = get_logger(__name__)


def _clip(text: str) -> str:
    """Cap turn fields sent to extractors (not the stored summary text)."""
    if len(text) <= THREAD_SUMMARY_TURN_FIELD_CHARS:
        return text
    return text[:THREAD_SUMMARY_TURN_FIELD_CHARS] + "..."


def _render_thread_memory_text(stored_playbook: object | None) -> str | None:
    playbook = ThreadOperationalPlaybook.from_storage(stored_playbook)
    if playbook is None:
        return None
    return format_thread_playbook_for_prompt(playbook.compact(), max_tokens=DEFAULT_THREAD_PLAYBOOK_MAX_TOKENS)


def should_write_thread_summary_delta(
    *,
    delta: list[list[ThreadMainMessageDomain]],
    previous_thread_memory: str | None,
    estimated_evidence_tokens: int = 0,
) -> tuple[bool, str]:
    """Whether pending aged-out turns should be merged now (vs left for the next run)."""
    if not delta:
        return False, "no_delta"

    if len(delta) >= THREAD_SUMMARY_MIN_AGED_TURNS:
        return True, "batch_threshold"

    if estimated_evidence_tokens >= THREAD_SUMMARY_EVIDENCE_TOKEN_BUDGET:
        return True, "evidence_budget"

    if previous_thread_memory:
        memory_tokens = count_tokens([SystemMessage(content=previous_thread_memory)])
        if memory_tokens > THREAD_SUMMARY_MAX_TOKENS:
            return True, "summary_over_max"

    return False, "defer_batch"


@dataclass(frozen=True, slots=True)
class _RollupPriorState:
    playbook_json: str | None
    recompress: bool


@dataclass(frozen=True, slots=True)
class _AppliedRollupMemory:
    delta: list[list[ThreadMainMessageDomain]]
    turn_blocks: list[str]
    operational_playbook: ThreadOperationalPlaybook
    playbook_json: str
    rendered_memory: str
    through_trigger_message_id: str
    prompt_tokens: int
    user_memory_changes: list[MemoryChangeExtraction]
    user_memory_snapshot: dict[int, UserMemory]


class ThreadMemoryRollupManager:
    """Rolls aged-out turns into ``thread_summaries`` and optional user-memory promotion."""

    def __init__(self, db: AsyncSession, tenant_id: int):
        self.db = db
        self.tenant_id = tenant_id
        self.repo = ThreadSummaryRepository(db)
        self.main_repo = MainMessageRepository(db)
        self.run_repo = AgentRunRepository(db)
        self.run_summary_repo = AgentRunSummaryRepository(db)
        self.run_message_repo = AgentRunMessageRepository(db)
        self.user_memory = UserMemoryService(db, tenant_id)
        self._mini_agent_service = None

    async def check_and_create_if_needed(self, thread_id: str) -> ThreadSummary | None:
        async with guard_thread_memory_rollup(self.db, tenant_id=self.tenant_id, thread_id=thread_id):
            return await self._check_and_create_if_needed_locked(thread_id)

    async def _check_and_create_if_needed_locked(self, thread_id: str) -> ThreadSummary | None:
        rows = sort_timeline_trigger_anchored(await self.main_repo.list_for_thread(thread_id))
        latest_rows = await self.repo.get_recent_summaries(thread_id, limit=1)
        previous = latest_rows[0] if latest_rows else None
        watermark = previous.through_trigger_message_id if previous is not None else None
        raw_delta = aged_out_uncovered_turns(
            rows,
            reserve_tail=DEFAULT_MAIN_TIMELINE_TURN_LIMIT,
            through_trigger_message_id=watermark,
        )
        delta = await self._filter_closed_turns(thread_id, raw_delta)
        if delta:
            previous_memory = _render_thread_memory_text(previous.operational_playbook if previous else None)
            turn_blocks = [await self._format_turn_for_summary(turn) for turn in delta]
            evidence_tokens = count_tokens([SystemMessage(content=block) for block in turn_blocks])
            should_write, reason = should_write_thread_summary_delta(
                delta=delta,
                previous_thread_memory=previous_memory,
                estimated_evidence_tokens=evidence_tokens,
            )
            if should_write:
                try:
                    return await self._write_cumulative(thread_id, previous, delta, write_reason=reason)
                except Exception as exc:
                    logger.error("Thread memory rollup failed for %s: %s", thread_id, exc, exc_info=True)
                    await self.db.rollback()
                    return None
            logger.info(
                "Thread memory rollup deferred for %s: %s aged-out turn(s) (%s)",
                thread_id,
                len(delta),
                reason,
            )
            return None

        if previous is None or not previous.through_trigger_message_id:
            logger.info("Thread memory rollup skipped for %s: no aged-out turns", thread_id)
            return None

        user_wm = previous.user_learning_through_trigger_message_id
        if user_wm == previous.through_trigger_message_id:
            logger.info("Thread memory rollup skipped for %s: no aged-out turns", thread_id)
            return None

        catchup_delta = await self._filter_closed_turns(
            thread_id,
            human_turns_between_watermarks(
                rows,
                reserve_tail=DEFAULT_MAIN_TIMELINE_TURN_LIMIT,
                start_trigger_message_id=user_wm,
                end_trigger_message_id=previous.through_trigger_message_id,
            ),
        )
        if not catchup_delta:
            return None
        try:
            await self._run_user_learning_only(thread_id, previous, catchup_delta)
            await self.db.commit()
        except Exception as exc:
            logger.error("User memory catch-up failed for %s: %s", thread_id, exc, exc_info=True)
            await self.db.rollback()
        return None

    async def _filter_closed_turns(
        self,
        thread_id: str,
        turns: list[list[ThreadMainMessageDomain]],
    ) -> list[list[ThreadMainMessageDomain]]:
        if not turns:
            return []
        trigger_ids = [turn[0].message_id for turn in turns if turn and turn[0].type == MESSAGE_TYPE_HUMAN]
        runs_by_trigger = await self.run_repo.list_for_triggers(thread_id, trigger_ids)
        statuses_by_trigger = {trigger_id: [run.status for run in runs] for trigger_id, runs in runs_by_trigger.items()}
        return filter_closed_turns(turns, statuses_by_trigger=statuses_by_trigger)

    async def _write_cumulative(
        self,
        thread_id: str,
        previous: ThreadSummary | None,
        delta: list[list[ThreadMainMessageDomain]],
        *,
        write_reason: str,
    ) -> ThreadSummary | None:
        thread = await self._load_thread(thread_id)
        if thread is None:
            return None

        base_version = previous.version if previous is not None else 0
        base_wm = previous.through_trigger_message_id if previous is not None else None
        logger.info(
            "Thread memory rollup starting for %s (%s): %s closed aged-out turn(s), base_summary_v=%s watermark=%s",
            thread_id,
            write_reason,
            len(delta),
            base_version,
            base_wm,
        )

        prior = self._prior_state(previous)
        turn_blocks = [await self._format_turn_for_summary(turn) for turn in delta]
        applied = await self._extract_applied_rollup_memory(
            thread_id,
            thread=thread,
            delta=delta,
            turn_blocks=turn_blocks,
            prior=prior,
        )
        if applied is None:
            logger.warning("Thread memory extractor returned nothing for %s; keeping previous version", thread_id)
            return None

        rows = sort_timeline_trigger_anchored(await self.main_repo.list_for_thread(thread_id))
        latest_rows = await self.repo.get_recent_summaries(thread_id, limit=1)
        latest = latest_rows[0] if latest_rows else None
        latest_wm = latest.through_trigger_message_id if latest is not None else None
        if not human_trigger_is_strictly_after(
            rows,
            candidate_trigger_message_id=applied.through_trigger_message_id,
            baseline_trigger_message_id=latest_wm,
        ):
            logger.info(
                "Thread memory rollup skipped stale write for %s: proposed through %s "
                "is not after latest summary through %s",
                thread_id,
                applied.through_trigger_message_id,
                latest_wm,
            )
            return None

        if latest is not None and (previous is None or latest.version > previous.version):
            previous = latest

        new_version = await self.repo.get_latest_version(thread_id) + 1
        domain = self._build_cumulative_domain(
            thread_id=thread_id,
            tenant_id=self.tenant_id,
            previous=previous,
            applied=applied,
            version=new_version,
        )
        row = await self._insert_summary_version(thread, domain)
        await self._attach_user_learning_watermark(
            thread_id=thread_id,
            thread=thread,
            row=row,
            previous=previous,
            applied=applied,
            prior=prior,
            summary_version=new_version,
        )
        await self.db.commit()
        logger.info(
            "Created cumulative thread memory v%s for %s (%s): %s aged-out turn(s) through %s",
            new_version,
            thread_id,
            write_reason,
            len(applied.delta),
            applied.through_trigger_message_id,
        )
        return row

    async def _load_thread(self, thread_id: str) -> ChatThread | None:
        return await self.db.scalar(
            select(ChatThread).where(ChatThread.id == thread_id, ChatThread.tenant_id == self.tenant_id)
        )

    @staticmethod
    def _prior_state(previous: ThreadSummary | None) -> _RollupPriorState:
        prior_playbook = ThreadOperationalPlaybook.from_storage(previous.operational_playbook) if previous else None
        if prior_playbook is not None:
            prior_playbook = prior_playbook.compact()
        playbook_json = json.dumps(prior_playbook.to_storage(), ensure_ascii=False) if prior_playbook else None
        recompress = False
        rendered = _render_thread_memory_text(prior_playbook.to_storage() if prior_playbook else None)
        if rendered:
            recompress = count_tokens([SystemMessage(content=rendered)]) > THREAD_SUMMARY_MAX_TOKENS
        return _RollupPriorState(playbook_json=playbook_json, recompress=recompress)

    async def _extract_applied_rollup_memory(
        self,
        thread_id: str,
        *,
        thread: ChatThread,
        delta: list[list[ThreadMainMessageDomain]],
        turn_blocks: list[str],
        prior: _RollupPriorState,
    ) -> _AppliedRollupMemory | None:
        snapshot: dict[int, UserMemory] = {}
        memories: list[MemoryPromptItem] = []
        if thread.user_id is not None:
            snapshot = await self.user_memory.snapshot_for_extraction(thread.user_id)
            memories = [user_memory_to_prompt(item) for item in snapshot.values()]

        logger.info(
            "Rollup memory extraction LLM call for %s: %s turn block(s) in prompt, "
            "active_user_memories=%s, recompress=%s",
            thread_id,
            len(turn_blocks),
            len(memories),
            prior.recompress,
        )
        extraction, turns_included = await self._extract_rollup_memory(
            thread_id,
            previous_playbook_json=prior.playbook_json,
            turn_blocks=turn_blocks,
            active_user_memories=memories,
            recompress=prior.recompress,
        )
        if extraction is None or turns_included <= 0:
            return None

        logger.info(
            "Rollup memory extraction parsed for %s: turns_included=%s, user_memory_changes=%s",
            thread_id,
            turns_included,
            len(extraction.user_memory_changes),
        )

        applied_delta = delta[:turns_included]
        applied_blocks = turn_blocks[:turns_included]
        operational_playbook = thread_playbook_from_extraction(extraction.thread)
        playbook_json = json.dumps(operational_playbook.to_storage(), ensure_ascii=False)
        rendered_memory = format_thread_playbook_for_prompt(
            operational_playbook,
            max_tokens=DEFAULT_THREAD_PLAYBOOK_MAX_TOKENS,
        )
        prompt_tokens = count_tokens([SystemMessage(content=block) for block in applied_blocks])
        if prior.playbook_json:
            prompt_tokens += count_tokens([SystemMessage(content=prior.playbook_json)])

        return _AppliedRollupMemory(
            delta=applied_delta,
            turn_blocks=applied_blocks,
            operational_playbook=operational_playbook,
            playbook_json=playbook_json,
            rendered_memory=rendered_memory,
            through_trigger_message_id=applied_delta[-1][0].message_id,
            prompt_tokens=prompt_tokens,
            user_memory_changes=list(extraction.user_memory_changes),
            user_memory_snapshot=snapshot,
        )

    @staticmethod
    def _build_cumulative_domain(
        *,
        thread_id: str,
        previous: ThreadSummary | None,
        applied: _AppliedRollupMemory,
        version: int,
        tenant_id: int,
    ) -> ThreadSummaryDomain:
        session_ids = [row.session_id for turn in applied.delta for row in turn if row.session_id]
        times = [row.timestamp for turn in applied.delta for row in turn if row.timestamp]
        prior_user_wm = previous.user_learning_through_trigger_message_id if previous is not None else None
        return ThreadSummaryDomain.create_cumulative(
            thread_id=thread_id,
            tenant_id=tenant_id,
            version=version,
            through_trigger_message_id=applied.through_trigger_message_id,
            user_learning_through_trigger_message_id=prior_user_wm,
            session_range={
                "from_session_id": session_ids[0] if session_ids else None,
                "to_session_id": session_ids[-1] if session_ids else None,
                "session_count": len(applied.delta),
                "from_trigger_message_id": applied.delta[0][0].message_id,
                "to_trigger_message_id": applied.through_trigger_message_id,
            },
            message_range={
                "from_time": min(times).isoformat() if times else None,
                "to_time": max(times).isoformat() if times else None,
                "count": sum(len(turn) for turn in applied.delta),
            },
            session_count=len(applied.delta),
            token_count_before=applied.prompt_tokens,
            token_count_after=count_tokens([SystemMessage(content=applied.rendered_memory)])
            if applied.rendered_memory
            else 0,
            operational_playbook=applied.operational_playbook,
        )

    async def _insert_summary_version(self, thread: ChatThread, domain: ThreadSummaryDomain) -> ThreadSummary:
        row = thread_summary_domain_to_db(domain)
        await self.repo.create(row)
        thread.summary_count += 1
        return row

    async def _attach_user_learning_watermark(
        self,
        *,
        thread_id: str,
        thread: ChatThread,
        row: ThreadSummary,
        previous: ThreadSummary | None,
        applied: _AppliedRollupMemory,
        prior: _RollupPriorState,
        summary_version: int,
    ) -> None:
        if thread.user_id is None:
            row.user_learning_through_trigger_message_id = applied.through_trigger_message_id
            return
        row.user_learning_through_trigger_message_id = await self._apply_user_memory_changes(
            thread_id=thread_id,
            thread=thread,
            delta=applied.delta,
            summary_version=summary_version,
            user_memory_changes=applied.user_memory_changes,
            snapshot=applied.user_memory_snapshot,
        )

    async def _run_user_learning_only(
        self,
        thread_id: str,
        previous: ThreadSummary,
        delta: list[list[ThreadMainMessageDomain]],
    ) -> None:
        thread = await self._load_thread(thread_id)
        if thread is None or thread.user_id is None:
            return
        turn_blocks = [await self._format_turn_for_summary(turn) for turn in delta]
        prior = self._prior_state(previous)
        snapshot = await self.user_memory.snapshot_for_extraction(thread.user_id)
        memories = [user_memory_to_prompt(item) for item in snapshot.values()]
        extraction, turns_included = await self._extract_rollup_memory(
            thread_id,
            previous_playbook_json=prior.playbook_json,
            turn_blocks=turn_blocks,
            active_user_memories=memories,
            recompress=prior.recompress,
        )
        if extraction is None or turns_included <= 0:
            return
        catchup_delta = delta[:turns_included]
        previous.user_learning_through_trigger_message_id = await self._apply_user_memory_changes(
            thread_id=thread_id,
            thread=thread,
            delta=catchup_delta,
            summary_version=previous.version,
            user_memory_changes=list(extraction.user_memory_changes),
            snapshot=snapshot,
        )

    async def _apply_user_memory_changes(
        self,
        *,
        thread_id: str,
        thread: ChatThread,
        delta: list[list[ThreadMainMessageDomain]],
        summary_version: int,
        user_memory_changes: list[MemoryChangeExtraction],
        snapshot: dict[int, UserMemory],
    ) -> str:
        assert thread.user_id is not None
        through_trigger_message_id = delta[-1][0].message_id
        if not user_memory_changes:
            logger.info(
                "User memory promotion skipped thread=%s summary_v=%s user_id=%s: model returned 0 user_memory_changes",
                thread_id,
                summary_version,
                thread.user_id,
            )
            return through_trigger_message_id

        sources_by_turn = {
            index: MemorySource(
                thread_id=thread_id,
                thread_summary_version=summary_version,
                extractor_version=4,
                trigger_message_id=human.message_id,
                evidence_at=human.timestamp,
            )
            for index, turn in enumerate(delta, 1)
            for human in turn
            if human.type == MESSAGE_TYPE_HUMAN
            and human.content.strip()
            and len(human.content) <= THREAD_SUMMARY_TURN_FIELD_CHARS
        }
        await self.user_memory.apply_memory_changes(
            user_id=thread.user_id,
            changes=[user_memory_change_from_extraction(change) for change in user_memory_changes],
            snapshot=snapshot,
            sources_by_turn=sources_by_turn,
            log_context=f"thread={thread_id} summary_v={summary_version}",
        )
        return through_trigger_message_id

    async def _format_turn_for_summary(self, turn: list[ThreadMainMessageDomain]) -> str:
        human = next(row for row in turn if row.type == MESSAGE_TYPE_HUMAN)
        lines = [f"User: {_clip(human.content)}"]
        ai_rows = [row for row in turn if row.type == MESSAGE_TYPE_AI]
        if not ai_rows:
            runs_by_trigger = await self.run_repo.list_for_triggers(human.thread_id, [human.message_id])
            for run in runs_by_trigger.get(human.message_id, []):
                run_detail = await self._run_detail_for_summary(run.id, run.agent_id)
                label = f"Execution ({run.status})"
                if run.agent_id is not None:
                    label = f"{label} agent {run.agent_id}"
                if run_detail:
                    lines.append(f"{label}: {_clip(run_detail)}")
            return "\n".join(lines)

        for index, ai in enumerate(ai_rows, start=1):
            header = "Assistant"
            if len(ai_rows) > 1:
                header = f"Assistant invoke {index}"
            if ai.agent_id is not None:
                header = f"{header} (agent {ai.agent_id})"
            lines.append(f"{header}: {_clip(ai.content)}")
            if not ai.agent_run_id:
                continue
            run_detail = await self._run_detail_for_summary(ai.agent_run_id, ai.agent_id)
            if run_detail:
                lines.append(f"Run detail: {_clip(run_detail)}")
        return "\n".join(lines)

    async def _run_detail_for_summary(self, run_id: str, agent_id: int | None) -> str | None:
        row = await self.run_summary_repo.get_for_run(self.tenant_id, run_id)
        if row is not None and row.summary_text:
            return row.summary_text

        messages = await self.run_message_repo.list_for_run(run_id)
        if not messages:
            return None
        lines: list[str] = []
        for message in messages:
            if agent_id is not None and message.agent_id != agent_id:
                continue
            content = message.content or ""
            if not content.strip():
                continue
            lines.append(f"{message.type}: {_clip(content)}")
        return "\n".join(lines) if lines else None

    async def _extract_rollup_memory(
        self,
        thread_id: str,
        *,
        previous_playbook_json: str | None,
        turn_blocks: list[str],
        active_user_memories: list[MemoryPromptItem],
        recompress: bool,
    ):
        if self._mini_agent_service is None:
            from apps.tenant_app_service.agents.mini_agent import MiniAgentService

            self._mini_agent_service = MiniAgentService.create(self.db, self.tenant_id)
        return await self._mini_agent_service.extract_rollup_memory(
            thread_id=thread_id,
            previous_playbook_json=previous_playbook_json,
            aged_out_turns=turn_blocks,
            active_user_memories=active_user_memories,
            recompress=recompress,
        )
