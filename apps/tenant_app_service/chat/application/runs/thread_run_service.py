"""Application layer — agent run + main timeline writes (one ``AsyncSession`` per call).

Persist human rows, create/update ``agent_runs``, promotion, active-run poll/repair,
invoke-outcome lifecycle. No LangGraph streaming.
**Callers:** ``ChatTurnService``, turn admission, ``ThreadService`` (read paths).
"""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import uuid4

from langchain_core.messages import AIMessage, HumanMessage
from sqlalchemy.ext.asyncio import AsyncSession

from apps.shared.infra.db.models import ChatThread
from apps.shared.infra.logging import get_logger
from apps.tenant_app_service.agents.langgraph_invoke import AgentInvokeOutcome
from apps.tenant_app_service.chat.application.runs.closure import RunClosureRollup, apply_run_closure
from apps.tenant_app_service.chat.application.runs.invoke_closure import closure_outcome_from_invoke
from apps.tenant_app_service.chat.domain import (
    ACTIVE_AGENT_RUN_STATUSES,
    AgentRun,
    AgentRunState,
    AgentRunStatus,
    ThreadMainMessageDomain,
    find_promotable_final_ai_row,
    sort_timeline_trigger_anchored,
)
from apps.tenant_app_service.chat.domain.agent_run.closure import RunClosureOutcome
from apps.tenant_app_service.chat.domain.agent_run.transitions import RunStatusUpdate
from apps.tenant_app_service.chat.domain.ports.agent_run import AgentRunRepositoryPort
from apps.tenant_app_service.chat.infrastructure.persistence.agent_run_message_repository import (
    AgentRunMessageRepository,
)
from apps.tenant_app_service.chat.infrastructure.persistence.agent_run_repository import AgentRunRepository
from apps.tenant_app_service.chat.infrastructure.persistence.main_message_repository import MainMessageRepository
from apps.tenant_app_service.chat.schemas import ActiveRunResponse, PendingHitlInfo
from apps.tenant_app_service.hitl.repository import HitlApprovalRepository

logger = get_logger(__name__)


class ThreadRunService:
    def __init__(
        self,
        db: AsyncSession,
        tenant_id: int,
        *,
        run_repo: AgentRunRepositoryPort | None = None,
    ):
        self.db = db
        self.tenant_id = tenant_id
        self.main_repo = MainMessageRepository(db)
        self.run_repo: AgentRunRepositoryPort = run_repo or AgentRunRepository(db)
        self.run_message_repo = AgentRunMessageRepository(db)

    async def send_human_and_create_runs(
        self,
        *,
        thread_id: str,
        content: str,
        agent_ids: list[int],
        message_metadata: dict | None = None,
    ) -> tuple[str, list]:
        """Persist one human on main and create agent runs (0..N)."""
        message_id = str(uuid4())
        await self.main_repo.insert_human(
            message_id=message_id,
            thread_id=thread_id,
            content=content,
            message_metadata=message_metadata,
        )
        thread = await self.db.get(ChatThread, thread_id)
        if thread:
            thread.message_count = (thread.message_count or 0) + 1

        runs = []
        for invoke_index, agent_id in enumerate(agent_ids):
            session_id = str(uuid4())
            run = await self.run_repo.create_run(
                tenant_id=self.tenant_id,
                thread_id=thread_id,
                agent_id=agent_id,
                trigger_message_id=message_id,
                invoke_index=invoke_index,
                session_id=session_id,
            )
            runs.append(run)

        return message_id, runs

    async def get_run(self, run_id: str) -> AgentRunState | None:
        return await self.run_repo.get_run(self.tenant_id, run_id)

    async def _load_aggregate(self, run_id: str) -> AgentRun | None:
        state = await self.get_run(run_id)
        return AgentRun.from_state(state) if state else None

    async def _persist_status_update(self, run_id: str, update: RunStatusUpdate | None) -> None:
        if update is None:
            return
        await self.run_repo.set_status(
            run_id,
            status=update.status,
            completed_at=update.completed_at,
        )

    async def mark_run_running(self, run_id: str) -> None:
        run = await self._load_aggregate(run_id)
        if run is None:
            return
        await self._persist_status_update(run_id, run.transition_to_running())

    async def is_run_cancelled(self, run_id: str) -> bool:
        run = await self.get_run(run_id)
        if run is None:
            return False
        return AgentRun.from_state(run).is_cancelled

    async def mark_run_failed_unless_cancelled(self, run_id: str) -> None:
        await self.mark_run_failed(run_id)

    async def mark_run_awaiting_hitl(self, run_id: str) -> None:
        run = await self._load_aggregate(run_id)
        if run is None:
            return
        await self._persist_status_update(run_id, run.transition_to_awaiting_hitl())

    async def mark_run_completed(self, run_id: str) -> None:
        run = await self._load_aggregate(run_id)
        if run is None:
            return
        await self._persist_status_update(run_id, run.transition_to_completed(datetime.now(UTC)))

    async def mark_run_failed(self, run_id: str) -> None:
        run = await self._load_aggregate(run_id)
        if run is None:
            return
        await self._persist_status_update(run_id, run.transition_to_failed(datetime.now(UTC)))

    async def cancel_agent_run(self, *, thread_id: str, run_id: str) -> AgentRunState:
        """Cancel an in-flight run (user Stop). Idempotent when already cancelled.

        Sets authoritative ``CANCELLED`` status here; stream teardown uses
        ``apply_run_closure(CANCELLED)`` which does not promote partial output.
        """
        from apps.shared.common.exceptions import ValidationError
        from apps.tenant_app_service.chat.agent_run_execution_registry import cancel_local

        existing = await self.run_repo.get_run(self.tenant_id, run_id)
        if not existing:
            from apps.shared.common.exceptions import ResourceNotFoundError

            raise ResourceNotFoundError(f"Agent run {run_id} not found")

        run = AgentRun.from_state(existing)
        run.ensure_belongs_to_thread(thread_id)
        if run.is_cancelled:
            cancel_local(run_id)
            return existing
        run.ensure_cancellable()

        now = datetime.now(UTC)
        cancelled = await self.run_repo.cancel_active_run(
            self.tenant_id,
            run_id,
            completed_at=now,
        )
        if cancelled is None:
            refreshed = await self.run_repo.get_run(self.tenant_id, run_id)
            if refreshed:
                refreshed_run = AgentRun.from_state(refreshed)
                if refreshed_run.is_cancelled:
                    cancel_local(run_id)
                    return refreshed
                if refreshed_run.is_terminal_finished:
                    raise refreshed_run.already_finished_cancel_error()
            raise ValidationError(
                "Agent run could not be cancelled",
                details={
                    "code": "RUN_CANCEL_FAILED",
                    "run_id": run_id,
                    "status": refreshed.status if refreshed else None,
                },
            )

        if cancelled.session_id:
            hitl_repo = HitlApprovalRepository(self.db)
            await hitl_repo.cancel_pending_for_session(
                self.tenant_id,
                cancelled.session_id,
                reason="agent_run_cancelled",
            )

        cancel_local(run_id)
        logger.info(
            "Agent run cancelled run_id=%s thread_id=%s tenant_id=%s",
            run_id,
            thread_id,
            self.tenant_id,
        )
        return cancelled

    async def promote_final_ai(
        self,
        *,
        run_id: str,
        thread_id: str,
        agent_id: int,
        trigger_message_id: str,
        invoke_index: int,
        session_id: str,
        final_message: AIMessage,
    ) -> ThreadMainMessageDomain | None:
        existing = await self.main_repo.get_promoted_ai_for_run(run_id)
        if existing:
            return existing

        from apps.tenant_app_service.agents.message_content import normalize_message_content

        message_id = final_message.id or str(uuid4())
        content = normalize_message_content(final_message.content)
        kwargs = final_message.additional_kwargs or {}
        row = await self.main_repo.insert_promoted_ai(
            message_id=str(message_id),
            thread_id=thread_id,
            content=content,
            agent_id=agent_id,
            trigger_message_id=trigger_message_id,
            agent_run_id=run_id,
            invoke_index=invoke_index,
            session_id=session_id,
            additional_kwargs=kwargs,
        )
        thread = await self.db.get(ChatThread, thread_id)
        if thread:
            thread.message_count = (thread.message_count or 0) + 1
        return row

    async def finalize_run_for_main(self, run_id: str) -> None:
        """Promote terminal run AI to main timeline and close the run when appropriate.

        Called after turn execution (or terminal HITL resolution), not from LangGraph nodes.
        Skips promotion while the run is paused for HITL or already failed/cancelled.
        """
        run_row = await self.run_repo.get_run(self.tenant_id, run_id)
        if not run_row:
            return

        run = AgentRun.from_state(run_row)
        if run.skips_finalize_promotion():
            if run.status != AgentRunStatus.AWAITING_HITL:
                return
            run_rows = await self.run_message_repo.list_for_run(run_id)
            if find_promotable_final_ai_row(run_rows) is None:
                return

        if not await self.main_repo.get_promoted_ai_for_run(run_id):
            run_rows = await self.run_message_repo.list_for_run(run_id)
            final_row = find_promotable_final_ai_row(run_rows)
            if final_row is not None:
                from apps.tenant_app_service.agents.message_persistence_adapters import (
                    agent_run_message_to_langchain,
                )

                lc_message = agent_run_message_to_langchain(final_row)
                if isinstance(lc_message, AIMessage):
                    await self.promote_final_ai(
                        run_id=run_id,
                        thread_id=run_row.thread_id,
                        agent_id=run_row.agent_id,
                        trigger_message_id=run_row.trigger_message_id,
                        invoke_index=run_row.invoke_index,
                        session_id=run_row.session_id,
                        final_message=lc_message,
                    )

        if run.should_mark_completed_after_finalize() or run.status == AgentRunStatus.AWAITING_HITL:
            await self.mark_run_completed(run_id)

    async def get_timeline(self, thread_id: str) -> list[ThreadMainMessageDomain]:
        rows = await self.main_repo.list_for_thread(thread_id)
        return sort_timeline_trigger_anchored(rows)

    async def list_runs_for_trigger(self, thread_id: str, trigger_message_id: str) -> list[AgentRunState]:
        return await self.run_repo.list_for_trigger(thread_id, trigger_message_id)

    async def list_runs_for_thread(self, thread_id: str) -> list[AgentRunState]:
        return await self.run_repo.list_for_thread(thread_id)

    async def list_runs_for_triggers(
        self,
        thread_id: str,
        trigger_message_ids: list[str],
    ) -> dict[str, list[AgentRunState]]:
        return await self.run_repo.list_for_triggers(thread_id, trigger_message_ids)

    async def list_runs_for_history_page(
        self,
        *,
        thread_id: str,
        agent_id: int,
        session_limit: int,
        before_session_id: str | None,
        session_id: str | None,
    ) -> tuple[list[AgentRunState], bool, str | None]:
        return await self.run_repo.list_runs_for_history_page(
            thread_id=thread_id,
            agent_id=agent_id,
            session_limit=session_limit,
            before_session_id=before_session_id,
            session_id=session_id,
        )

    async def get_run_by_session_id(self, session_id: str) -> AgentRunState | None:
        return await self.run_repo.get_by_session_id(session_id)

    async def get_trigger_human_message(
        self,
        thread_id: str,
        trigger_message_id: str,
    ) -> ThreadMainMessageDomain | None:
        return await self.main_repo.get_by_message_id(thread_id, trigger_message_id)

    async def load_trigger_human_langchain(
        self,
        thread_id: str,
        trigger_message_id: str,
    ) -> HumanMessage | None:
        domain = await self.get_trigger_human_message(thread_id, trigger_message_id)
        if not domain:
            return None
        return HumanMessage(id=domain.message_id, content=domain.content)

    async def get_active_runs(
        self,
        *,
        thread_id: str,
        agent_id: int,
        repair: bool = True,
    ) -> list[AgentRunState]:
        """Executing runs (``queued`` / ``running``), newest first. Paused HITL runs are excluded."""
        runs = list(await self.run_repo.list_active_for_thread_agent(thread_id, agent_id))
        if not runs:
            latest = await self.run_repo.get_latest_for_thread_agent(thread_id, agent_id)
            if latest and latest.status in ACTIVE_AGENT_RUN_STATUSES:
                runs = [latest]

        if not repair:
            return runs

        repaired: list[AgentRunState] = []
        for run in runs:
            run = await self.repair_run_if_needed(run)
            if run.status in ACTIVE_AGENT_RUN_STATUSES:
                repaired.append(run)
        return repaired

    async def any_active_runs(
        self,
        *,
        thread_id: str,
        agent_id: int,
        repair: bool = True,
    ) -> bool:
        """True when the thread has at least one executing agent run."""
        return bool(
            await self.get_active_runs(
                thread_id=thread_id,
                agent_id=agent_id,
                repair=repair,
            )
        )

    async def get_active_run(
        self,
        *,
        thread_id: str,
        agent_id: int,
        repair: bool = True,
    ) -> ActiveRunResponse:
        """Poll snapshot: newest executing run + pending HITL (paused runs are not ``active``)."""
        runs = await self.get_active_runs(
            thread_id=thread_id,
            agent_id=agent_id,
            repair=repair,
        )
        run = runs[0] if runs else None

        pending_hitl = None
        pending_row = await HitlApprovalRepository(self.db).get_latest_pending_by_thread(self.tenant_id, thread_id)
        if pending_row:
            pending_hitl = PendingHitlInfo(
                proposal_id=pending_row.proposal_id,
                tool_name=pending_row.tool_name,
                session_id=pending_row.session_id,
            )

        if run is None:
            return ActiveRunResponse(
                run_id=None,
                session_id=None,
                run_status=None,
                pending_hitl=pending_hitl,
            )

        return ActiveRunResponse(
            run_id=run.id,
            session_id=run.session_id,
            run_status=run.status,
            pending_hitl=pending_hitl,
        )

    async def on_invoke_outcome(
        self,
        run_id: str | None,
        outcome: AgentInvokeOutcome,
        *,
        rollup: RunClosureRollup | None = None,
    ) -> None:
        await apply_run_closure(
            self,
            run_id=run_id,
            outcome=closure_outcome_from_invoke(outcome),
            rollup=rollup,
        )

    async def on_resume_started(self, run_id: str) -> bool:
        """Claim ``awaiting_hitl`` before checkpoint resume stream."""
        run = await self._load_aggregate(run_id)
        if run is None:
            return False
        transition = run.transition_resume_from_hitl()
        if transition is None:
            return False
        return await self.run_repo.transition_status(
            run_id,
            expected=transition.expected,
            new=transition.new,
        )

    async def repair_run_if_needed(self, run: AgentRunState) -> AgentRunState:
        """Close stuck ``running`` runs that already produced a terminal reply."""
        if run.status != AgentRunStatus.RUNNING:
            return run

        now = datetime.now(UTC)
        run_rows = await self.run_message_repo.list_for_run(run.id)
        if find_promotable_final_ai_row(run_rows):
            await apply_run_closure(
                self,
                run_id=run.id,
                outcome=RunClosureOutcome.COMPLETED,
            )
            refreshed = await self.run_repo.get_run(self.tenant_id, run.id)
            return refreshed or run

        promoted = await self.main_repo.get_promoted_ai_for_run(run.id)
        repair_update = AgentRun.from_state(run).transition_repair_complete(
            now,
            promoted_on_main=promoted is not None,
        )
        if repair_update is not None:
            await self._persist_status_update(run.id, repair_update)
            refreshed = await self.run_repo.get_run(self.tenant_id, run.id)
            return refreshed or run

        return run

    async def reconcile_before_new_turn(self, thread_id: str, agent_id: int) -> None:
        """Repair orphan ACTIVE runs so a new user message is not blocked."""
        hitl_repo = HitlApprovalRepository(self.db)
        pending = await hitl_repo.get_latest_pending_by_thread(self.tenant_id, thread_id)
        pending_session_id = pending.session_id if pending else None
        now = datetime.now(UTC)

        for run in await self.run_repo.list_active_for_thread_agent(thread_id, agent_id):
            if pending_session_id and run.session_id == pending_session_id:
                continue
            run = await self.repair_run_if_needed(run)
            close_update = AgentRun.from_state(run).transition_reconcile_close(now)
            if close_update is not None:
                await apply_run_closure(
                    self,
                    run_id=run.id,
                    outcome=RunClosureOutcome.RECONCILED_BEFORE_NEW_TURN,
                )
                refreshed = await self.run_repo.get_run(self.tenant_id, run.id)
                if refreshed:
                    run = refreshed
