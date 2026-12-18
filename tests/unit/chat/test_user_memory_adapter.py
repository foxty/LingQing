"""Verify tenant scoping and budget forwarding on the learned-memory adapter."""

from unittest.mock import AsyncMock, patch

import pytest

from apps.tenant_app_service.chat.infrastructure.adapters.user_memory_adapter import ChatUserMemoryAdapter


@pytest.mark.asyncio
@pytest.mark.parametrize("budget_tokens", [None, 0, 250])
async def test_user_memory_adapter_scopes_reads_and_forwards_budget(budget_tokens):
    adapter = ChatUserMemoryAdapter(tenant_id=1)

    with (
        patch("apps.shared.infra.db.session.app_db_session") as open_session,
        patch(
            "apps.tenant_app_service.chat.infrastructure.adapters.user_memory_adapter.UserMemoryService"
        ) as service_factory,
    ):
        session = open_session.return_value
        render = AsyncMock(return_value="# Learned user context")
        service_factory.return_value.render_prompt_markdown = render

        assert await adapter.render_learned_memory_for_prompt(2, 10, budget_tokens=budget_tokens) == ""
        open_session.assert_not_called()
        service_factory.assert_not_called()

        assert (
            await adapter.render_learned_memory_for_prompt(1, 10, budget_tokens=budget_tokens)
            == "# Learned user context"
        )
        session.__aenter__.assert_awaited_once()
        service_factory.assert_called_once_with(session.__aenter__.return_value, 1)
        render.assert_awaited_once_with(10, budget_tokens=budget_tokens)
        session.__aexit__.assert_awaited_once_with(None, None, None)
