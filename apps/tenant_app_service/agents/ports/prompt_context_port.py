"""Harness-owned prompt assembly (in-process, no chat import).

Splits pinned thread history vs run transcript, trims/compresses, in-run compact.
**Not** DB load — use :class:`~apps.tenant_app_service.agents.ports.agent_run_context_port.AgentRunContextPort`
for ``load_prompt_context`` / ``persist_run_messages``.
"""

from __future__ import annotations

from typing import Protocol

from langchain_core.messages import BaseMessage, SystemMessage
from langchain_core.runnables import RunnableConfig
from langchain_core.tools import BaseTool
from sqlalchemy.ext.asyncio import AsyncSession

from apps.tenant_app_service.agents.domain import AgentRuntimeContext, PromptContextStats
from apps.tenant_app_service.agents.ports.agent_run_port import AgentRunPort


class PromptContextPort(Protocol):
    """Build the LLM prompt view from full conversation state."""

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
        """Return messages for the model, removed ids, and prep stats."""
