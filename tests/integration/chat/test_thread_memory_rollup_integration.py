"""Verify cumulative playbooks and explicit user memory changes across rollups."""

import json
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

    def addition(content: str) -> dict:
        return {
            "action": "add",
            "kind": "preference",
            "content": content,
            "confidence": 0.9,
            "evidence_turn": 1,
            "evidence_scope": "explicit_durable",
        }

    replacement = {**addition(old_preference), "action": "supersede"}
    responses = iter(
        [
            MiniAgentResult(content="Initial progress"),
            MiniAgentResult(
                structured_data={
                    "thread": playbook,
                    "user_memory_changes": [addition(old_preference), addition(deleted)],
                }
            ),
            MiniAgentResult(content="Progress after the second batch"),
            MiniAgentResult(
                structured_data={
                    "thread": {**playbook, "open_items": ["Check the example output"]},
                    "user_memory_changes": [
                        addition(old_preference.upper() + "."),
                        addition(deleted),
                        addition(new_preference),
                        replacement,
                        {**addition("Checked the example."), "evidence_scope": "unclear"},
                    ],
                }
            ),
            MiniAgentResult(content="Progress after the third batch"),
            RuntimeError("extractor unavailable"),
        ]
    )
    prompts = []

    async def execute(self, *, user_prompt, **kwargs):
        prompts.append(user_prompt)
        response = next(responses)
        if isinstance(response, Exception):
            raise response
        return response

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
                human_content=f"{old_preference}. {old_preference.upper()}. {deleted}. {new_preference}.",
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
    replacement["target_id"] = edited.id
    assert await service.delete_item(user_id, items[deleted].id)
    await db.commit()

    await add_turns(THREAD_SUMMARY_MIN_AGED_PAIRS)
    second = await manager.check_and_create_if_needed(thread.id)
    assert second is not None and second.version == 2
    assert constraint in prompts[3]
    assert f'"content":"{corrected}","protected":true' in prompts[3]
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


@pytest.mark.integration
@pytest.mark.asyncio
async def test_rollup_reconciles_a_snapshot_using_the_original_turn_not_the_rollup_time(
    pg_async_db_session, sample_tenant_user_thread, monkeypatch
):
    db = pg_async_db_session
    thread, tenant_id, user_id = sample_tenant_user_thread
    old = "Use wide charts"
    new = "Use narrow charts"
    retired = "Use dashed labels"
    withdrawal = "Stop using dashed labels"
    batch = THREAD_SUMMARY_MIN_AGED_PAIRS
    suggestion = f"{new} by default instead?"
    confirmation = "Yes, make that my default."
    turns = [f"{old}. {retired}."] + ["Review sample"] * (batch - 1) + [withdrawal, confirmation]

    async def execute(*, config, user_prompt, **kwargs):
        if config.agent_name != "MemoryExtractor":
            return MiniAgentResult(content="Example progress")
        payload = user_prompt.split("Active user memories (reference data for user_memory_changes only):\n")[1]
        snapshot = json.loads(payload.split("\n\nTurns merged")[0])
        assert snapshot["omitted"] == 0
        memories = snapshot["items"]
        base = {"confidence": 0.98, "evidence_turn": 1, "evidence_scope": "explicit_durable"}
        if not memories:
            changes = [{**base, "action": "add", "kind": "preference", "content": text} for text in (old, retired)]
        else:
            assert user_prompt.index(suggestion) < user_prompt.index(f"Turn 2:\nUser: {confirmation}")
            ids = {item["content"]: item["id"] for item in memories}
            assert all(set(item) == {"id", "kind", "content", "protected"} for item in memories)
            changes = [
                {
                    **base,
                    "action": "supersede",
                    "kind": "preference",
                    "target_id": ids[old],
                    "content": new,
                    "evidence_turn": 2,
                },
                {**base, "action": "invalidate", "target_id": ids[retired]},
            ]
        return MiniAgentResult(structured_data={"thread": {}, "user_memory_changes": changes})

    executor = AsyncMock(side_effect=execute)
    monkeypatch.setattr(MiniAgentExecutor, "execute", executor)
    manager = ThreadSummaryManager(db, tenant_id)
    service = UserMemoryService(db, tenant_id)
    message_ids = []
    for index in range(DEFAULT_MAIN_TIMELINE_TURN_LIMIT + 2 * batch):
        message_ids.append(str(uuid4()))
        await seed_completed_turn_with_promoted_ai(
            db,
            tenant_id=tenant_id,
            thread_id=thread.id,
            agent_id=thread.agent_id,
            session_id=str(uuid4()),
            human_message_id=message_ids[-1],
            human_content=turns[index] if index < len(turns) else "Review sample",
            ai_message_id=str(uuid4()),
            ai_content=suggestion if index == batch else "Reviewed",
        )
        if index + 1 == DEFAULT_MAIN_TIMELINE_TURN_LIMIT + batch:
            assert await manager.check_and_create_if_needed(thread.id)
            before = {item.content: item.id for item in await service.list_active_items(user_id)}
            assert set(before) == {old, retired}

    assert await manager.check_and_create_if_needed(thread.id)
    assert executor.await_count == 4
    [active] = await service.list_active_items(user_id)
    assert (active.id, active.content) == (before[old], new)
    assert active.source["trigger_message_id"] == message_ids[batch + 1]
    assert confirmation not in json.dumps(active.source)
    invalidated = await service._repo.get_by_id(user_id, before[retired])
    assert invalidated.status == "invalidated" and invalidated.content == ""
    assert invalidated.source.trigger_message_id == message_ids[batch]
    prompt = await service.render_prompt_markdown(user_id)
    assert new in prompt and old not in prompt and retired not in prompt
