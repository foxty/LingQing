"""Ephemeral attachment manifest inserted before the trigger human on each LLM call."""

from langchain_core.messages import BaseMessage, HumanMessage, SystemMessage
from langchain_core.runnables import RunnableConfig

from apps.shared.media_processing.chat_manifest import build_media_manifest_content
from apps.tenant_app_service.agents.domain import AgentRuntimeContext
from apps.tenant_app_service.agents.ports.run_scope import AgentRunScope
from apps.tenant_app_service.agents.tools.media.trigger_access import trusted_trigger_id


async def attach_media_manifest(
    messages: list[BaseMessage],
    *,
    config: RunnableConfig,
    runtime: AgentRuntimeContext,
) -> list[BaseMessage]:
    """Insert a system manifest before the trigger human; does not mutate stored messages."""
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
