"""manage_user_memory explicit tool."""

from contextlib import asynccontextmanager
from unittest.mock import AsyncMock

import pytest
from langchain_core.runnables import RunnableConfig

from apps.tenant_app_service.agents.tools.tool_result import ToolResultStatus
from apps.tenant_app_service.agents.tools.user_memory import manage_user_memory
from apps.tenant_app_service.user_memory.promotion_stats import MemoryPromotionStats


@pytest.mark.asyncio
async def test_manage_user_memory_requires_trigger_message_id(runnable_config):
    config = RunnableConfig(configurable=dict(runnable_config["configurable"]))
    result = await manage_user_memory.ainvoke(
        {
            "action": "add",
            "content": "Prefer metric units",
            "kind": "preference",
            "reason": "user asked",
        },
        config=config,
    )
    assert result.status == ToolResultStatus.ERROR
    assert "trigger_message_id" in result.content


@pytest.mark.asyncio
async def test_manage_user_memory_add_commits_with_trigger_provenance(monkeypatch, runnable_config):
    captured: dict = {}
    db = AsyncMock()

    @asynccontextmanager
    async def fake_app_db_session():
        yield db

    class _FakeService:
        def __init__(self, db, tenant_id):
            self.db = db

        async def apply_explicit_memory_change(self, user_id, change, *, source):
            captured["user_id"] = user_id
            captured["change"] = change
            captured["source"] = source
            stats = MemoryPromotionStats(proposed=1)
            stats.added = 1
            return stats

    monkeypatch.setattr(
        "apps.tenant_app_service.agents.tools.user_memory.session.app_db_session",
        fake_app_db_session,
    )
    monkeypatch.setattr("apps.tenant_app_service.agents.tools.user_memory.UserMemoryService", _FakeService)

    config = RunnableConfig(
        configurable={
            **runnable_config["configurable"],
            "trigger_message_id": "human-trigger-1",
            "run_id": "run-abc",
        }
    )
    result = await manage_user_memory.ainvoke(
        {
            "action": "add",
            "content": "Prefer metric units",
            "kind": "preference",
            "reason": "user asked",
        },
        config=config,
    )
    assert result.status == ToolResultStatus.SUCCESS
    assert captured["source"].trigger_message_id == "human-trigger-1"
    assert captured["source"].run_id == "run-abc"
    assert captured["source"].user_corrected is True
    db.commit.assert_awaited_once()