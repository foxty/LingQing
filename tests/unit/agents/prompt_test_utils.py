"""Shared helpers for agent prompt unit tests (not production code)."""

from __future__ import annotations

from apps.tenant_app_service.agents.agent_config import AgentConfig
from apps.tenant_app_service.agents.domain import AgentRuntimeContext
from apps.tenant_app_service.agents.prompt.system_context import (
    build_agent_core_system_message,
    build_loaded_skills_system_message,
    build_skills_catalog_system_message,
)


def concat_agent_skill_system_text(
    agent_config: AgentConfig,
    loaded_skills: list[str],
    runtime: AgentRuntimeContext,
) -> str:
    """Concatenate agent_core + skills_catalog + loaded_skills section bodies."""
    parts: list[str] = []
    for message in (
        build_agent_core_system_message(agent_config, runtime),
        build_skills_catalog_system_message(agent_config, runtime),
        build_loaded_skills_system_message(agent_config, runtime, loaded_skills),
    ):
        if message is not None and message.content.strip():
            parts.append(message.content)
    return "\n\n".join(parts).strip()