"""Verify cumulative playbooks and explicit user memory changes across rollups."""

from unittest.mock import AsyncMock
from uuid import uuid4

import pytest

from apps.tenant_app_service.agents.context.assemble.defaults import DEFAULT_MAIN_TIMELINE_TURN_LIMIT
from apps.tenant_app_service.agents.context.derive.memory_budget import THREAD_SUMMARY_MIN_AGED_PAIRS
from apps.tenant_app_service.agents.mini.domain import MiniAgentResult
from apps.tenant_app_service.agents.mini.executor import MiniAgentExecutor
from apps.tenant_app_service.chat.conversation_memory_manager import ConversationMemoryManager
from apps.tenant_app_service.chat.infrastructure.adapters.user_memory_adapter import ChatUserMemoryAdapter
from apps.tenant_app_service.chat.thread_summary_manager import ThreadSummaryManager
from apps.tenant_app_service.user_memory.services import UserMemoryService
from tests.integration.helpers.thread_run_seed import seed_completed_turn_with_promoted_ai


@pytest.mark.integration
@pytest.mark.asyncio
async def test_rollups_keep_playbook_context_and_do_not_relearn_edited_or_deleted_memory(
    pg_async_db_session, sample_tenant_user_thread, monkeypatch
):
    db = pg_async_db_session
    thread, tenant_id, user_id = sample_tenant_user_thread
    old_preference = "Use blue labels on charts"
    corrected = "Use green labels on charts"
    deleted = "Prefer dotted grid lines"
    new_preference = "Prefer dotted axis lines"
    constraint = "Only use synthetic input in this thread"
    playbook = {"constraints": [{"kind": "guardrail", "content": constraint, "confidence": 0.9}]}

    def candidate(content: str) -> dict:
        return {"kind": "preference", "content": content, "confidence": 0.9}

    execute = AsyncMock(
        side_effect=[
            MiniAgentResult(content="Initial progress"),
            MiniAgentResult(
                structured_data={"thread": playbook, "user_candidates": [candidate(old_preference), candidate(deleted)]}
            ),
            MiniAgentResult(content="Progress after the second batch"),
            MiniAgentResult(
                structured_data={
                    "thread": {**playbook, "open_items": ["Check the example output"]},
                    "user_candidates": [
                        candidate(old_preference.upper() + "."),
                        candidate(deleted),
                        candidate(new_preference),
                    ],
                }
            ),
            MiniAgentResult(content="Progress after the third batch"),
            RuntimeError("extractor unavailable"),
        ]
    )
    monkeypatch.setattr(MiniAgentExecutor, "execute", execute)

    async def add_turns(count: int) -> str:
        run_id = ""
        for _ in range(count):
            run_id = await seed_completed_turn_with_promoted_ai(
                db,
                tenant_id=tenant_id,
                thread_id=thread.id,
                agent_id=thread.agent_id,
                session_id=str(uuid4()),
                human_message_id=str(uuid4()),
                human_content="Check the example.",
                ai_message_id=str(uuid4()),
                ai_content="Checked the example.",
            )
        return run_id

    manager = ThreadSummaryManager(db, tenant_id)
    await add_turns(DEFAULT_MAIN_TIMELINE_TURN_LIMIT + THREAD_SUMMARY_MIN_AGED_PAIRS)
    first = await manager.check_and_create_if_needed(thread.id)
    assert first is not None and first.version == 1

    service = UserMemoryService(db, tenant_id)
    items = {item.content: item for item in await service.list_active_items(user_id)}
    assert set(items) == {old_preference, deleted}
    edited = await service.edit_item(user_id, items[old_preference].id, content=corrected)
    assert edited.id == items[old_preference].id
    assert await service.delete_item(user_id, items[deleted].id)
    await db.commit()

    await add_turns(THREAD_SUMMARY_MIN_AGED_PAIRS)
    second = await manager.check_and_create_if_needed(thread.id)
    assert second is not None and second.version == 2
    assert constraint in execute.await_args_list[3].kwargs["user_prompt"]
    assert second.operational_playbook["constraints"] == playbook["constraints"]
    assert {item.content for item in await service.list_active_items(user_id)} == {corrected, new_preference}

    run_id = await add_turns(THREAD_SUMMARY_MIN_AGED_PAIRS)
    third = await manager.check_and_create_if_needed(thread.id)
    assert third is not None and third.version == 3
    assert third.summary_content == "Progress after the third batch"
    assert third.operational_playbook == second.operational_playbook
    assert await manager.check_and_create_if_needed(thread.id) is None

    user_context = await ChatUserMemoryAdapter(tenant_id).render_learned_memory_for_prompt(tenant_id, user_id)
    assert corrected in user_context
    assert new_preference in user_context
    assert old_preference not in user_context
    assert deleted not in user_context

    context = ConversationMemoryManager(db, thread.id, tenant_id=tenant_id, agent_id=thread.agent_id, run_id=run_id)
    messages = await context.load_messages_with_summary()
    playbook_message = next(
        message for message in messages if message.additional_kwargs.get("summary_type") == "thread_playbook"
    )
    assert constraint in playbook_message.content
    assert "Check the example output" in playbook_message.content
