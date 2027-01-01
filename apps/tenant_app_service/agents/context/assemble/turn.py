"""Per-LLM-call prompt assembly: ephemeral system stack + conversation shaping."""

from __future__ import annotations

from dataclasses import replace

from langchain_core.messages import BaseMessage, SystemMessage
from langchain_core.runnables import RunnableConfig
from langchain_core.tools import BaseTool
from sqlalchemy.ext.asyncio import AsyncSession

from apps.tenant_app_service.agents.agent_config import AgentConfig
from apps.tenant_app_service.agents.context.assemble.defaults import (
    PromptLoadLimits,
    default_prompt_load_limits,
)
from apps.tenant_app_service.agents.context.assemble.media_manifest import attach_media_manifest
from apps.tenant_app_service.agents.context.assemble.stack import build_ephemeral_system_messages
from apps.tenant_app_service.agents.context.assemble.transcript_split import split_pinned_and_run_transcript
from apps.tenant_app_service.agents.context.compact.agent_run_summary_service import compact_prepared_messages
from apps.tenant_app_service.agents.domain import AgentRuntimeContext, PromptContextStats
from apps.tenant_app_service.agents.message_preparer import MessagePreparer
from apps.tenant_app_service.agents.ports.agent_run_port import AgentRunPort
from apps.tenant_app_service.agents.ports.harness_ports import resolve_harness_ports
from apps.tenant_app_service.agents.tools.media.trigger_access import trusted_trigger_id


def _merge_prompt_stats(
    *,
    pinned_count: int,
    run_stats: PromptContextStats,
    system_count: int,
    final_conversation_count: int,
) -> PromptContextStats:
    return replace(
        run_stats,
        original_count=pinned_count + run_stats.original_count,
        final_count=system_count + final_conversation_count,
    )


class PromptContextBuilder:
    """Harness entry point for LLM prompt shaping (implements :class:`PromptContextPort`)."""

    def __init__(self, agent_config: AgentConfig) -> None:
        self._agent_config = agent_config
        self._preparer = MessagePreparer(
            agent_config.agent_name,
            max_messages=agent_config.prompt_run_tail_message_groups,
        )

    async def build_system_messages_for_llm_turn(
        self,
        *,
        state: dict,
        config: RunnableConfig,
        runtime: AgentRuntimeContext,
        loaded_skills: list[str],
    ) -> list[SystemMessage]:
        """Ephemeral system stack: core, profile, learned user memory, environment, skills."""
        return await build_ephemeral_system_messages(
            state=state,
            agent_config=self._agent_config,
            runtime=runtime,
            loaded_skills=loaded_skills,
            user_memory_port=resolve_harness_ports(config).user_memory_port,
        )

    def thread_history_load_limits(self) -> PromptLoadLimits:
        """How much thread history chat loads in ``load_history`` (main-line turns from agent YAML)."""
        return default_prompt_load_limits(
            main_timeline_turn_limit=self._agent_config.main_timeline_turn_limit,
        )

    async def prepare_for_llm_turn(
        self,
        *,
        conversation_messages: list[BaseMessage],
        system_messages: list[SystemMessage],
        config: RunnableConfig,
        db: AsyncSession,
        runtime: AgentRuntimeContext,
        tools: list[BaseTool] | None,
        agent_run_port: AgentRunPort | None,
    ) -> tuple[list[BaseMessage], set[str], PromptContextStats]:
        """Build the full prompt for one ``llm_call`` (run path or legacy full transcript)."""
        configurable = config.get("configurable") or {}
        run_id = configurable.get("run_id")
        trigger_message_id = trusted_trigger_id(config, runtime)

        if run_id and runtime.thread_id and agent_run_port is not None:
            prepared, removed_ids, stats = await self._prepare_chat_run_turn(
                conversation_messages=conversation_messages,
                system_messages=system_messages,
                config=config,
                db=db,
                runtime=runtime,
                tools=tools,
                agent_run_port=agent_run_port,
                run_id=str(run_id),
                trigger_message_id=trigger_message_id,
            )
        else:
            prepared, removed_ids, stats = await self._preparer.prepare_for_llm(
                conversation_messages,
                system_messages,
                config,
            )

        prepared = await attach_media_manifest(
            prepared,
            config=config,
            runtime=runtime,
            tools=tools,
        )
        return prepared, removed_ids, stats

    async def _prepare_chat_run_turn(
        self,
        *,
        conversation_messages: list[BaseMessage],
        system_messages: list[SystemMessage],
        config: RunnableConfig,
        db: AsyncSession,
        runtime: AgentRuntimeContext,
        tools: list[BaseTool] | None,
        agent_run_port: AgentRunPort,
        run_id: str,
        trigger_message_id: str | None,
    ) -> tuple[list[BaseMessage], set[str], PromptContextStats]:
        pinned, run_transcript = split_pinned_and_run_transcript(
            conversation_messages,
            trigger_message_id=trigger_message_id,
        )

        prepared_run, removed_ids, run_stats = await self._preparer.prepare_transcript_slice(
            run_transcript,
            config,
        )
        shaped_conversation = pinned + prepared_run

        compacted = await compact_prepared_messages(
            shaped_conversation,
            db=db,
            tenant_id=runtime.tenant.tenant_id,
            thread_id=runtime.thread_id,
            run_id=run_id,
            tools=tools,
            agent_run_port=agent_run_port,
            model_profile_id=self._agent_config.model_profile_id(),
            context_limits=None,
            trigger_message_id=trigger_message_id,
            in_run_summary_budget=self._agent_config.in_run_summary_budget(),
        )

        stats = _merge_prompt_stats(
            pinned_count=len(pinned),
            run_stats=run_stats,
            system_count=len(system_messages),
            final_conversation_count=len(compacted),
        )
        return system_messages + compacted, removed_ids, stats
