"""Chat adapter implementing :class:`AgentRunPort` for one agent run."""

from __future__ import annotations

from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from typing import Any, TypeVar

from langchain_core.messages import BaseMessage, ToolMessage
from langchain_core.runnables import RunnableConfig
from sqlalchemy.ext.asyncio import AsyncSession

from apps.shared.infra.db.session import app_db_session
from apps.tenant_app_service.agents.context.assemble.defaults import (
    DEFAULT_MAIN_TIMELINE_TURN_LIMIT,
    PromptLoadLimits,
)
from apps.tenant_app_service.agents.context.compact.in_run_compact_meta import InRunCompactEvent
from apps.tenant_app_service.agents.domain import AgentRuntimeContext, ToolConfig
from apps.tenant_app_service.agents.ports.agent_run_context_port import RunSummaryRecord
from apps.tenant_app_service.agents.ports.agent_run_port import AgentRunPort
from apps.tenant_app_service.agents.ports.run_scope import AgentRunScope
from apps.tenant_app_service.agents.ports.tool_hitl import ToolHitlDecision
from apps.tenant_app_service.chat.conversation_memory_manager import ConversationMemoryManager
from apps.tenant_app_service.chat.hitl_tool_gate import ChatHitlToolGate
from apps.tenant_app_service.chat.infrastructure.adapters.agent_run_lifecycle import ChatAgentRunLifecycle
from apps.tenant_app_service.chat.infrastructure.persistence.agent_run_message_repository import (
    AgentRunMessageRepository,
)
from apps.tenant_app_service.chat.infrastructure.persistence.agent_run_summary_repository import (
    AgentRunSummaryRepository,
)

_T = TypeVar("_T")


class ChatAgentRunPort:
    """Single chat implementation of :class:`AgentRunPort` (context, lifecycle, HITL).

    Each port method opens ``app_db_session()`` for its own transaction scope.
    """

    def __init__(
        self,
        *,
        tenant_id: int,
        agent_id: int,
        run_id: str,
    ) -> None:
        self._tenant_id = tenant_id
        self._agent_id = agent_id
        self._run_id = run_id

    @asynccontextmanager
    async def _session(self) -> AsyncIterator[AsyncSession]:
        async with app_db_session() as session:
            yield session

    def _manager(self, db: AsyncSession, scope: AgentRunScope) -> ConversationMemoryManager:
        return ConversationMemoryManager(
            db_session=db,
            thread_id=scope.thread_id,
            tenant_id=scope.tenant_id,
            agent_id=scope.agent_id,
            run_id=scope.run_id,
        )

    async def _with_db(self, coro_factory: Callable[[AsyncSession], Any]) -> _T:
        async with self._session() as db:
            return await coro_factory(db)

    async def load_prompt_context(
        self,
        scope: AgentRunScope,
        *,
        load_limits: PromptLoadLimits | None = None,
    ) -> list[BaseMessage]:
        async def _load(db: AsyncSession) -> list[BaseMessage]:
            limits = load_limits or PromptLoadLimits()
            main_turns = (
                limits.main_timeline_turn_limit
                if limits.main_timeline_turn_limit is not None
                else DEFAULT_MAIN_TIMELINE_TURN_LIMIT
            )
            return await self._manager(db, scope).load_messages_with_summary(
                main_timeline_turn_limit=main_turns,
                run_message_limit=limits.run_message_limit,
            )

        return await self._with_db(_load)

    async def persist_run_messages(
        self,
        scope: AgentRunScope,
        messages: list[BaseMessage],
        config: RunnableConfig,
        *,
        deduplicate: bool = True,
    ) -> None:
        async def _persist(db: AsyncSession) -> None:
            await self._manager(db, scope).add_messages(messages, config, deduplicate=deduplicate)

        await self._with_db(_persist)

    async def get_in_run_summary(self, tenant_id: int, run_id: str) -> RunSummaryRecord | None:
        async def _get(db: AsyncSession) -> RunSummaryRecord | None:
            row = await AgentRunSummaryRepository(db).get_for_run(tenant_id, run_id)
            if row is None or not row.summary_text:
                return None
            return RunSummaryRecord(
                summary_text=row.summary_text,
                cutoff_message_id=row.cutoff_message_id,
            )

        return await self._with_db(_get)

    async def upsert_in_run_summary(
        self,
        *,
        tenant_id: int,
        thread_id: str,
        run_id: str,
        summary_text: str,
        cutoff_message_id: str | None,
        through_agent_run_message_id: int | None,
        compact_event: InRunCompactEvent | None = None,
    ) -> None:
        async def _upsert(db: AsyncSession) -> None:
            await AgentRunSummaryRepository(db).upsert(
                tenant_id=tenant_id,
                thread_id=thread_id,
                run_id=run_id,
                summary_text=summary_text,
                cutoff_message_id=cutoff_message_id,
                through_agent_run_message_id=through_agent_run_message_id,
                compact_event=compact_event,
            )

        await self._with_db(_upsert)

    async def resolve_run_message_db_id(self, message_id: str, run_id: str) -> int | None:
        async def _resolve(db: AsyncSession) -> int | None:
            row = await AgentRunMessageRepository(db).get_message_by_message_id(message_id)
            if row is None or row.run_id != run_id:
                return None
            return row.id

        return await self._with_db(_resolve)

    async def hydrate_prompt_messages(
        self,
        messages: list[BaseMessage],
        *,
        tenant_id: int,
    ) -> list[BaseMessage]:
        from apps.tenant_app_service.hitl.history import hydrate_hitl_history_messages

        async def _hydrate(session: AsyncSession) -> list[BaseMessage]:
            return await hydrate_hitl_history_messages(messages, tenant_id=tenant_id, db=session)

        return await self._with_db(_hydrate)

    async def generate_in_run_summary(
        self,
        *,
        tenant_id: int,
        thread_id: str,
        run_id: str,
        previous_summary: str | None,
        prefix_text: str,
    ) -> str | None:
        async def _summarize(db: AsyncSession) -> str | None:
            from apps.tenant_app_service.agents.mini_agent import MiniAgentService

            return await MiniAgentService.create(db, tenant_id).generate_in_run_summary(
                thread_id=thread_id,
                run_id=run_id,
                previous_summary=previous_summary,
                prefix_text=prefix_text,
            )

        return await self._with_db(_summarize)

    async def mark_run_awaiting_hitl(self, run_id: str) -> None:
        async def _mark(db: AsyncSession) -> None:
            await ChatAgentRunLifecycle(db, self._tenant_id).mark_run_awaiting_hitl(run_id)

        await self._with_db(_mark)

    async def is_run_cancelled(self, run_id: str) -> bool:
        async def _check(db: AsyncSession) -> bool:
            return await ChatAgentRunLifecycle(db, self._tenant_id).is_run_cancelled(run_id)

        return await self._with_db(_check)

    def evaluate_tool_approval(self, tool_config: ToolConfig | None) -> ToolHitlDecision:
        from apps.tenant_app_service.hitl.policy_engine import evaluate_approval_decision

        decision = evaluate_approval_decision(tool_config)
        return ToolHitlDecision(
            action=decision.action,
            reason=decision.reason,
            risk_level=getattr(decision, "risk_level", "medium"),
        )

    async def resolve_tool_hitl_decision(
        self,
        tool_config: ToolConfig | None,
        *,
        tool_name: str,
        tool_args: dict[str, Any],
        config: RunnableConfig,
    ) -> ToolHitlDecision:
        from apps.tenant_app_service.agents.context import extract_runtime_context
        from apps.tenant_app_service.hitl.liveapp_job_schedule_policy import augment_scheduled_task_hitl_decision

        base = self.evaluate_tool_approval(tool_config)
        runtime = extract_runtime_context(config)
        return await augment_scheduled_task_hitl_decision(
            base,
            tool_name=tool_name,
            tool_args=tool_args,
            tenant_id=runtime.user.tenant_id,
            config=config,
        )

    async def gate_tool_call(
        self,
        *,
        runtime: AgentRuntimeContext,
        config: RunnableConfig,
        tool_name: str,
        tool_call_id: str,
        tool_args: dict[str, Any],
        decision: ToolHitlDecision,
        additional_kwargs: dict[str, Any],
    ) -> tuple[ToolMessage | None, str | None]:
        async def _gate(db: AsyncSession):
            return await ChatHitlToolGate(db, self._tenant_id).gate_tool_call(
                runtime=runtime,
                config=config,
                tool_name=tool_name,
                tool_call_id=tool_call_id,
                tool_args=tool_args,
                decision=decision,
                additional_kwargs=additional_kwargs,
            )

        return await self._with_db(_gate)

    @asynccontextmanager
    async def hitl_tool_execution_guard(self, proposal_id: str) -> AsyncIterator[None]:
        async with self._session() as db:
            async with ChatHitlToolGate(db, self._tenant_id).hitl_tool_execution_guard(proposal_id):
                yield


def chat_agent_run_port_for_run(
    *,
    tenant_id: int,
    agent_id: int,
    run_id: str,
) -> AgentRunPort:
    """Production factory wired into ``RunnableConfig.agent_run_port``."""
    return ChatAgentRunPort(
        tenant_id=tenant_id,
        agent_id=agent_id,
        run_id=run_id,
    )
