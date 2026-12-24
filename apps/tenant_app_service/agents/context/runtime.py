"""LangGraph runnable config ↔ agent runtime context (not LLM prompt assembly)."""

from langchain_core.runnables import RunnableConfig

from apps.tenant_app_service.agents.domain import (
    AgentCapabilityProfile,
    AgentRuntimeContext,
    AgentTenantContext,
    AgentUserContext,
)


def extract_runtime_context(config: RunnableConfig) -> AgentRuntimeContext:
    """Extract runtime context from LangGraph config."""
    if not config:
        raise ValueError("RunnableConfig is required for this Agent!")
    configurable = config.get("configurable") or {}
    runtime_dict = configurable.get("runtime", {})
    if not runtime_dict:
        raise ValueError("Runtime context is missing in RunnableConfig")
    runtime = AgentRuntimeContext.model_validate(runtime_dict)
    trigger_id = configurable.get("trigger_message_id")
    if not runtime.trigger_message_id and isinstance(trigger_id, str):
        runtime.trigger_message_id = trigger_id
    return runtime


def create_agent_runtime_tenant_context(tenant_id: int, tenant_name: str, config: dict[str, any]) -> AgentTenantContext:
    return AgentTenantContext(
        tenant_id=tenant_id,
        tenant_name=tenant_name,
        config=config,
    )


def create_agent_runtime_context(
    tenant_context: AgentTenantContext,
    user_context: AgentUserContext,
    agent_id: int,
    agent_name: str,
    thread_id: str,
    session_id: str,
    capability_profile: AgentCapabilityProfile | None = None,
    trigger_message_id: str | None = None,
) -> AgentRuntimeContext:
    return AgentRuntimeContext(
        tenant=tenant_context,
        user=user_context,
        agent_id=agent_id,
        agent_name=agent_name,
        thread_id=thread_id,
        session_id=session_id,
        capability_profile=capability_profile,
        trigger_message_id=trigger_message_id,
    )


def create_thread_id(user_id: int, tenant_id: int, agent_id: int) -> str:
    return f"{tenant_id}_{user_id}_{agent_id}"


__all__ = [
    "AgentRuntimeContext",
    "AgentTenantContext",
    "AgentUserContext",
    "create_agent_runtime_context",
    "create_agent_runtime_tenant_context",
    "create_thread_id",
    "extract_runtime_context",
]
