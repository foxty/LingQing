"""Agent context package.

- :mod:`runtime` — ``RunnableConfig`` → :class:`~apps.tenant_app_service.agents.domain.AgentRuntimeContext`.
- :mod:`assemble` — ephemeral system stack + per-``llm_call`` conversation shaping (read path).
- :mod:`compact` — in-run transcript compression.
- :mod:`derive` — rollup policy constants; persistence in chat / ``user_memory``.

Bulk load into graph state: chat + :class:`~apps.tenant_app_service.agents.ports.agent_run_context_port.AgentRunContextPort`.
"""

from apps.tenant_app_service.agents.context.runtime import (
    AgentRuntimeContext,
    AgentTenantContext,
    AgentUserContext,
    create_agent_runtime_context,
    create_agent_runtime_tenant_context,
    create_thread_id,
    extract_runtime_context,
)

__all__ = [
    "AgentRuntimeContext",
    "AgentTenantContext",
    "AgentUserContext",
    "create_agent_runtime_context",
    "create_agent_runtime_tenant_context",
    "create_thread_id",
    "extract_runtime_context",
]
