"""Unit tests for prompt context orchestration (Layer A pin + Layer B trim)."""

from unittest.mock import AsyncMock, patch

import pytest
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage
from langchain_core.runnables import RunnableConfig

from apps.tenant_app_service.agents.agent_config import AgentConfig
from apps.tenant_app_service.agents.domain import AgentRuntimeContext, AgentTenantContext, AgentUserContext
from apps.tenant_app_service.agents.memory.prompt_context import PromptContextBuilder


def _runtime() -> AgentRuntimeContext:
    return AgentRuntimeContext(
        tenant=AgentTenantContext(tenant_id=1, tenant_name="t", config={}),
        user=AgentUserContext(user_id=1, username="u", role="admin", tenant_id=1, tenant_name="t"),
        agent_id=1,
        agent_name="Test",
        thread_id="thread-1",
        session_id="sess",
    )


@pytest.mark.asyncio
async def test_prompt_context_pins_long_term_under_trim():
    builder = PromptContextBuilder(AgentConfig({"agent_id": 1, "name": "Test", "memory": {"runtime": {"tail_message_groups": 3}}}))

    long_main = [
        SystemMessage(content="summary"),
        HumanMessage(id="h-old", content="x" * 5000),
        AIMessage(id="ai-old", content="y" * 5000),
        HumanMessage(id="trigger", content="go"),
    ]
    run_msgs = [
        AIMessage(id="ai-1", content="a", tool_calls=[{"id": "c1", "name": "t", "args": {}}]),
        ToolMessage(id="t-1", content="b" * 8000, tool_call_id="c1"),
        AIMessage(id="ai-2", content="c"),
        AIMessage(id="ai-3", content="d"),
        AIMessage(id="ai-4", content="e"),
    ]
    conversation = long_main + run_msgs

    with patch(
        "apps.tenant_app_service.agents.memory.prompt_context.compact_prepared_messages",
        new_callable=AsyncMock,
        side_effect=lambda messages, **kwargs: messages,
    ):
        messages, removed, stats = await builder.prepare_for_llm_turn(
            conversation_messages=conversation,
            system_messages=[SystemMessage(content="sys")],
            config=RunnableConfig(configurable={"run_id": "run-1", "trigger_message_id": "trigger"}),
            db=AsyncMock(),
            runtime=_runtime(),
            tools=[],
            agent_run_port=AsyncMock(),
        )

    assert messages[0].content == "sys"
    assert messages[1].content == "summary"
    assert messages[4].id == "trigger"
    assert len(long_main) == 4
    assert stats.original_count == 4 + 5