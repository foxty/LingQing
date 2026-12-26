"""Ephemeral attachment manifest inserted before the trigger human on each LLM call."""

from langchain_core.messages import BaseMessage, HumanMessage, SystemMessage
from langchain_core.runnables import RunnableConfig
from langchain_core.tools import BaseTool

from apps.shared.media_processing.chat_manifest import build_media_manifest_content
from apps.tenant_app_service.agent_catalog.domain import chat_media_enabled_for_effective_tools
from apps.tenant_app_service.agents.domain import AgentRuntimeContext
from apps.tenant_app_service.agents.ports.run_scope import AgentRunScope
from apps.tenant_app_service.agents.tools.media.trigger_access import trusted_trigger_id


def _effective_tool_names(tools: list[BaseTool] | None) -> list[str]:
    if not tools:
        return []
    return [name for tool in tools if (name := getattr(tool, "name", None))]


async def attach_media_manifest(
    messages: list[BaseMessage],
    *,
    config: RunnableConfig,
    runtime: AgentRuntimeContext,
    tools: list[BaseTool] | None = None,
) -> list[BaseMessage]:
    """Insert a system manifest before the trigger human; does not mutate stored messages."""
    if tools is not None and not chat_media_enabled_for_effective_tools(_effective_tool_names(tools)):
        return messages
    trigger_id = trusted_trigger_id(config, runtime)
    if not trigger_id:
        return messages
    trigger_index = next(
        (i for i, message in enumerate(messages) if isinstance(message, HumanMessage) and message.id == trigger_id),
        None,
    )
    if trigger_index is None:
        return messages

    configurable = config.get("configurable") or {}
    run_id = configurable.get("run_id")
    port = configurable.get("agent_run_port")
    if not run_id or port is None or not runtime.thread_id:
        return messages

    scope = AgentRunScope(
        runtime.tenant.tenant_id,
        runtime.thread_id,
        str(run_id),
        runtime.agent_id,
    )
    media_parts = await port.load_trigger_ingress_media_parts(
        scope,
        trigger_message_id=trigger_id,
        user_id=runtime.user.user_id,
    )
    manifest_text = build_media_manifest_content(media_parts)
    if not manifest_text:
        return messages

    manifest = SystemMessage(content=manifest_text)
    return [*messages[:trigger_index], manifest, messages[trigger_index], *messages[trigger_index + 1 :]]
