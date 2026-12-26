"""Unit tests for ChatAgentRunPort context I/O."""

from contextlib import asynccontextmanager
from unittest.mock import AsyncMock, patch

import pytest
from uuid import uuid4

from langchain_core.messages import HumanMessage

from apps.tenant_app_service.agents.ports.run_scope import AgentRunScope
from apps.shared.media.chat_paths import chat_media_file_ref
from apps.tenant_app_service.chat.infrastructure.adapters.agent_run_port_adapter import ChatAgentRunPort

_MODULE = "apps.tenant_app_service.chat.infrastructure.adapters.agent_run_port_adapter"


def _port(**kwargs) -> ChatAgentRunPort:
    defaults = {"tenant_id": 1, "agent_id": 2, "run_id": "run-1"}
    defaults.update(kwargs)
    return ChatAgentRunPort(**defaults)


def _patch_app_db(db: AsyncMock):
    @asynccontextmanager
    async def fake_app_db_session():
        yield db

    return patch(f"{_MODULE}.app_db_session", fake_app_db_session)


@pytest.mark.asyncio
async def test_load_prompt_context_delegates_to_conversation_memory_manager():
    db = AsyncMock()
    adapter = _port()
    scope = AgentRunScope(tenant_id=1, thread_id="thread-1", run_id="run-1", agent_id=2)
    expected = [HumanMessage(content="hello")]

    with _patch_app_db(db), patch(f"{_MODULE}.ConversationMemoryManager") as manager_cls:
        manager = AsyncMock()
        manager.load_messages_with_summary.return_value = expected
        manager_cls.return_value = manager

        result = await adapter.load_prompt_context(scope)

    assert result == expected
    manager.load_messages_with_summary.assert_awaited_once()


@pytest.mark.asyncio
async def test_persist_run_messages_delegates_to_conversation_memory_manager():
    db = AsyncMock()
    adapter = _port()
    scope = AgentRunScope(tenant_id=1, thread_id="thread-1", run_id="run-1", agent_id=2)
    messages = [HumanMessage(content="save me")]
    config = {"configurable": {"runtime": {}}}

    with _patch_app_db(db), patch(f"{_MODULE}.ConversationMemoryManager") as manager_cls:
        manager = AsyncMock()
        manager_cls.return_value = manager

        await adapter.persist_run_messages(scope, messages, config, deduplicate=False)

    manager.add_messages.assert_awaited_once_with(messages, config, deduplicate=False)


@pytest.mark.asyncio
async def test_get_in_run_summary_maps_repository_row():
    db = AsyncMock()
    adapter = _port()
    row = type("Row", (), {"summary_text": "summary", "cutoff_message_id": "cut-1"})()

    with _patch_app_db(db), patch(f"{_MODULE}.AgentRunSummaryRepository") as repo_cls:
        repo = AsyncMock()
        repo.get_for_run.return_value = row
        repo_cls.return_value = repo

        record = await adapter.get_in_run_summary(tenant_id=1, run_id="run-1")

    assert record is not None
    assert record.summary_text == "summary"
    assert record.cutoff_message_id == "cut-1"


@pytest.mark.asyncio
async def test_get_in_run_summary_returns_none_when_empty_summary():
    db = AsyncMock()
    adapter = _port()
    row = type("Row", (), {"summary_text": "", "cutoff_message_id": None})()

    with _patch_app_db(db), patch(f"{_MODULE}.AgentRunSummaryRepository") as repo_cls:
        repo = AsyncMock()
        repo.get_for_run.return_value = row
        repo_cls.return_value = repo

        assert await adapter.get_in_run_summary(tenant_id=1, run_id="run-1") is None


@pytest.mark.asyncio
async def test_resolve_run_message_db_id_scoped_to_run():
    db = AsyncMock()
    adapter = _port()
    row = type("Row", (), {"id": 99, "run_id": "run-1"})()

    with _patch_app_db(db), patch(f"{_MODULE}.AgentRunMessageRepository") as repo_cls:
        repo = AsyncMock()
        repo.get_message_by_message_id.return_value = row
        repo_cls.return_value = repo

        assert await adapter.resolve_run_message_db_id("msg-1", "run-1") == 99
        assert await adapter.resolve_run_message_db_id("msg-1", "other-run") is None


@pytest.mark.asyncio
async def test_load_trigger_ingress_media_parts_reads_human_metadata():
    db = AsyncMock()
    adapter = _port()
    scope = AgentRunScope(tenant_id=1, thread_id="thread-1", run_id="run-1", agent_id=2)
    media_id = uuid4()
    domain = type(
        "Domain",
        (),
        {
            "type": "human",
            "message_metadata": {
                "content_parts": [
                    {
                        "type": "file",
                        "media_id": str(media_id),
                        "filename": "notes.txt",
                        "mime_type": "text/plain",
                        "status": "ready",
                    },
                    {"type": "file", "filename": "failed.pdf", "mime_type": "application/pdf", "status": "failed"},
                ]
            },
        },
    )()

    with _patch_app_db(db), patch(
        "apps.tenant_app_service.chat.infrastructure.persistence.thread_repository.ThreadRepository"
    ) as thread_repo_cls, patch(f"{_MODULE}.MainMessageRepository") as main_repo_cls:
        thread_repo = AsyncMock()
        thread_repo.is_owned_by.return_value = True
        thread_repo_cls.return_value = thread_repo
        main_repo = AsyncMock()
        main_repo.get_by_message_id.return_value = domain
        main_repo_cls.return_value = main_repo

        parts = await adapter.load_trigger_ingress_media_parts(
            scope, trigger_message_id="msg-trigger", user_id=9
        )

    assert len(parts) == 1
    assert parts[0].media_id == media_id
    assert parts[0].filename == "notes.txt"
    assert parts[0].file_ref == chat_media_file_ref(
        tenant_id=1, thread_id="thread-1", media_id=str(media_id), filename="notes.txt"
    )