"""Prod liveapp_job schedule_task must pause at HITL without invoking the tool."""

from contextlib import asynccontextmanager
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

import pytest
from langchain_core.messages import ToolMessage
from langchain_core.runnables import RunnableConfig

from apps.tenant_app_service.agents.agent_config import AgentConfig
from apps.tenant_app_service.agents.ports.tool_hitl import HITL_ACTION_ALLOW, HITL_ACTION_REQUIRE_HITL, ToolHitlDecision
from apps.tenant_app_service.agents.tool_executor import ToolExecutor
from apps.tenant_app_service.agents.tools import ToolResult


@pytest.mark.asyncio
async def test_hitl_gate_blocks_schedule_task_before_persist(runnable_config):
    mock_tool = AsyncMock()
    mock_tool.ainvoke.side_effect = AssertionError("schedule_task must not run when HITL blocks")

    mock_tool_config = MagicMock()
    mock_tool_config.tool = mock_tool
    mock_tool_config.limit = 10
    mock_tool_config.cacheable = False
    mock_tool_config.cache_invalidates = []
    mock_tool_config.result_retention = "transient"

    agent_config = MagicMock(spec=AgentConfig)
    agent_config.get_tool_config.return_value = mock_tool_config
    executor = ToolExecutor(agent_config, "test_agent")

    class _Port:
        async def resolve_tool_hitl_decision(self, tool_config, *, tool_name, tool_args, config):
            return ToolHitlDecision(action=HITL_ACTION_REQUIRE_HITL, reason="prod", risk_level="high")

        async def gate_tool_call(self, **kwargs):
            return (
                ToolMessage(
                    id=str(uuid4()),
                    content="Tool 'schedule_task' was rejected by approver.",
                    tool_call_id=kwargs["tool_call_id"],
                ),
                "hitl_x",
            )

        @asynccontextmanager
        async def hitl_tool_execution_guard(self, proposal_id: str):
            yield

    config = RunnableConfig(
        configurable={
            **runnable_config["configurable"],
            "agent_run_port": _Port(),
        }
    )

    call = {
        "id": "call_1",
        "name": "schedule_task",
        "args": {
            "task_type": "liveapp_job",
            "task_config": {"environment": "prod", "app_id": 1, "job_name": "j", "entrypoint": "jobs/x.py"},
        },
    }

    message, _, _ = await executor.execute_single_tool(call, {}, config)
    mock_tool.ainvoke.assert_not_called()
    assert "rejected" in message.content.lower()


@pytest.mark.asyncio
async def test_dev_liveapp_job_schedule_allowed_without_hitl_block(runnable_config):
    mock_tool = AsyncMock()
    mock_tool.ainvoke.return_value = ToolResult.success("ok")

    mock_tool_config = MagicMock()
    mock_tool_config.tool = mock_tool
    mock_tool_config.limit = 10
    mock_tool_config.cacheable = False
    mock_tool_config.cache_invalidates = []
    mock_tool_config.result_retention = "transient"

    agent_config = MagicMock(spec=AgentConfig)
    agent_config.get_tool_config.return_value = mock_tool_config
    executor = ToolExecutor(agent_config, "test_agent")

    class _Port:
        async def resolve_tool_hitl_decision(self, tool_config, *, tool_name, tool_args, config):
            return ToolHitlDecision(action=HITL_ACTION_ALLOW, reason="ok")

        async def gate_tool_call(self, **kwargs):
            return None, None

        @asynccontextmanager
        async def hitl_tool_execution_guard(self, proposal_id: str):
            yield

    config = RunnableConfig(
        configurable={
            **runnable_config["configurable"],
            "agent_run_port": _Port(),
        }
    )

    call = {
        "id": "call_2",
        "name": "schedule_task",
        "args": {
            "task_type": "liveapp_job",
            "task_config": {"environment": "dev", "app_id": 1, "job_name": "j", "entrypoint": "jobs/x.py"},
        },
    }

    await executor.execute_single_tool(call, {}, config)
    mock_tool.ainvoke.assert_awaited_once()