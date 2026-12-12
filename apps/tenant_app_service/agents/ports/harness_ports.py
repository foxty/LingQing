"""Resolve injectable harness ports from RunnableConfig."""

from __future__ import annotations

from dataclasses import dataclass

from langchain_core.runnables import RunnableConfig

from apps.tenant_app_service.agents.ports.agent_run_port import AgentRunPort
from apps.tenant_app_service.agents.ports.user_memory_port import UserMemoryPort


@dataclass(frozen=True)
class HarnessPorts:
    agent_run_port: AgentRunPort | None
    user_memory_port: UserMemoryPort | None


def resolve_harness_ports(config: RunnableConfig) -> HarnessPorts:
    configurable = config.get("configurable") or {}
    run_port = configurable.get("agent_run_port")
    memory_port = configurable.get("user_memory_port")
    if run_port is not None and not isinstance(run_port, AgentRunPort):
        raise TypeError("configurable.agent_run_port must implement AgentRunPort")
    if memory_port is not None and not isinstance(memory_port, UserMemoryPort):
        raise TypeError("configurable.user_memory_port must implement UserMemoryPort")
    return HarnessPorts(
        agent_run_port=run_port,
        user_memory_port=memory_port,
    )
