"""Unit tests for first-message thread title generation."""

from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from apps.tenant_app_service.chat.domain.thread.thread import thread_needs_auto_title
from apps.tenant_app_service.chat.turn_service import ChatTurnService


@pytest.mark.parametrize(
    ("title", "expected"),
    [
        (None, True),
        ("", True),
        ("   ", True),
        ("Slack DM with U123", False),
        ("Workbench topic", False),
    ],
)
def test_thread_needs_auto_title(title, expected):
    assert thread_needs_auto_title(title) is expected


@pytest.fixture
def chat_turn_service():
    service = ChatTurnService(tenant_id=1, db=AsyncMock())
    service.logger = MagicMock()
    return service


@pytest.mark.asyncio
async def test_create_thread_title_skips_when_title_already_set(chat_turn_service):
    thread = MagicMock(message_count=0, title="Slack channel thread 123.456")
    with patch(
        "apps.tenant_app_service.chat.application.turn.turn_helpers.ThreadService"
    ) as thread_service_cls:
        thread_service_cls.return_value.get_thread = AsyncMock(return_value=thread)
        thread_service_cls.return_value.update_thread_title = AsyncMock()

        result = await chat_turn_service.maybe_auto_generate_thread_title(
            "hello",
            "1_1_-1_abc",
            "session-1",
        )

    assert result is None
    thread_service_cls.return_value.update_thread_title.assert_not_called()


@pytest.mark.asyncio
async def test_create_thread_title_untitled_thread_uses_incoming_message(chat_turn_service):
    thread = MagicMock(message_count=3, title=None)
    with (
        patch(
            "apps.tenant_app_service.chat.application.turn.turn_helpers.ThreadService"
        ) as thread_service_cls,
        patch(
            "apps.tenant_app_service.agents.mini_agent.MiniAgentService"
        ) as mini_agent_cls,
    ):
        thread_service = thread_service_cls.return_value
        thread_service.get_thread = AsyncMock(return_value=thread)
        thread_service.update_thread_title = AsyncMock()
        mini_agent_cls.return_value.common_llm_call = AsyncMock(return_value="Follow-up title")

        result = await chat_turn_service.maybe_auto_generate_thread_title(
            "follow-up message",
            "1_1_-1_abc",
            "session-1",
        )

    assert result == "Follow-up title"
    call_kwargs = mini_agent_cls.return_value.common_llm_call.await_args.kwargs
    assert call_kwargs["user_prompt"] == "follow-up message"


@pytest.mark.asyncio
async def test_create_thread_title_generates_and_persists(chat_turn_service):
    thread = MagicMock(message_count=0, title=None)
    with (
        patch(
            "apps.tenant_app_service.chat.application.turn.turn_helpers.ThreadService"
        ) as thread_service_cls,
        patch(
            "apps.tenant_app_service.agents.mini_agent.MiniAgentService"
        ) as mini_agent_cls,
    ):
        thread_service = thread_service_cls.return_value
        thread_service.get_thread = AsyncMock(return_value=thread)
        thread_service.update_thread_title = AsyncMock()
        mini_agent_cls.return_value.common_llm_call = AsyncMock(return_value="  Revenue Q3  ")

        result = await chat_turn_service.maybe_auto_generate_thread_title(
            "What was revenue in Q3?",
            "1_1_-1_abc",
            "session-1",
        )

    assert result == "Revenue Q3"
    thread_service.update_thread_title.assert_awaited_once_with("1_1_-1_abc", "Revenue Q3")
    mini_agent_cls.assert_called_once_with(chat_turn_service.db, chat_turn_service.tenant_id)


@pytest.mark.asyncio
async def test_create_thread_title_fallback_on_llm_failure(chat_turn_service):
    thread = MagicMock(message_count=0, title=None)
    long_content = "x" * 40
    with (
        patch(
            "apps.tenant_app_service.chat.application.turn.turn_helpers.ThreadService"
        ) as thread_service_cls,
        patch(
            "apps.tenant_app_service.agents.mini_agent.MiniAgentService"
        ) as mini_agent_cls,
    ):
        thread_service = thread_service_cls.return_value
        thread_service.get_thread = AsyncMock(return_value=thread)
        thread_service.update_thread_title = AsyncMock()
        mini_agent_cls.return_value.common_llm_call = AsyncMock(side_effect=RuntimeError("llm down"))

        result = await chat_turn_service.maybe_auto_generate_thread_title(
            long_content,
            "1_1_-1_abc",
            "session-1",
        )

    assert result == ("x" * 15) + "..."
    thread_service.update_thread_title.assert_awaited_once()