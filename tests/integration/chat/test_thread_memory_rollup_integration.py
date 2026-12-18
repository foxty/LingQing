"""Verify cumulative playbooks and explicit user memory changes across rollups."""

import json
from collections import deque
from uuid import uuid4

import pytest

from apps.tenant_app_service.agents.context.assemble.defaults import DEFAULT_MAIN_TIMELINE_TURN_LIMIT
from apps.tenant_app_service.agents.context.derive.memory_budget import THREAD_SUMMARY_MIN_AGED_TURNS
from apps.tenant_app_service.agents.mini.domain import MiniAgentResult
from apps.tenant_app_service.agents.mini.executor import MiniAgentExecutor
from apps.tenant_app_service.chat.conversation_memory_manager import ConversationMemoryManager
from apps.tenant_app_service.chat.infrastructure.adapters.user_memory_adapter import ChatUserMemoryAdapter
from apps.tenant_app_service.chat.thread_memory_rollup_manager import ThreadMemoryRollupManager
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
    playbook_v2 = {**playbook, "open_items": ["Check the example output"]}
    rollup_queue = deque(
        [
            {
                "thread": {**playbook, "narrative": "Initial progress"},
                "user_memory_changes": [addition(old_preference), addition(deleted)],
            },
            {
                "thread": {**playbook_v2, "narrative": "Progress after the second batch"},
                "user_memory_changes": [
                    addition(old_preference.upper() + "."),
                    addition(deleted),
                    addition(new_preference),
                    replacement,
                    {**addition("Checked the example."), "evidence_scope": "unclear"},
                ],
            },
            {
                "thread": {**playbook_v2, "narrative": "Progress after the third batch"},
                "user_memory_changes": [],
            },
        ]
    )
    prompts: list[tuple[str, str]] = []

    async def execute(self, config, context, user_prompt):
        prompts.append((config.agent_name, user_prompt))
        if config.agent_name == "RollupMemoryExtractor":
            return MiniAgentResult(structured_data=rollup_queue.popleft())
        raise AssertionError(f"unexpected mini agent {config.agent_name}")

    monkeypatch.setattr(MiniAgentExecutor, "execute", execute)

    manager = ThreadMemoryRollupManager(db, tenant_id)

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

    await add_turns(DEFAULT_MAIN_TIMELINE_TURN_LIMIT + THREAD_SUMMARY_MIN_AGED_TURNS + 2)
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

    await add_turns(THREAD_SUMMARY_MIN_AGED_TURNS)
    second = await manager.check_and_create_if_needed(thread.id)
    assert second is not None and second.version == 2
    rollup_prompts = [body for agent, body in prompts if agent == "RollupMemoryExtractor"]
    assert constraint in rollup_prompts[1]
    assert f'"content":"{corrected}","protected":true' in rollup_prompts[1]
    assert second.operational_playbook["constraints"] == playbook["constraints"]
    assert {item.content for item in await service.list_active_items(user_id)} == {corrected, new_preference}

    run_id = await add_turns(THREAD_SUMMARY_MIN_AGED_TURNS)
    third = await manager.check_and_create_if_needed(thread.id)
    assert third is not None and third.version == 3
    assert third.operational_playbook["narrative"] == "Progress after the third batch"

    def _without_narrative(playbook: dict) -> dict:
        return {key: value for key, value in playbook.items() if key != "narrative"}

    assert _without_narrative(third.operational_playbook) == _without_narrative(second.operational_playbook)
    assert await manager.check_and_create_if_needed(thread.id) is None

    user_context = await ChatUserMemoryAdapter(tenant_id).render_learned_memory_for_prompt(tenant_id, user_id)
    assert corrected in user_context
    assert new_preference in user_context
    assert old_preference not in user_context
    assert deleted not in user_context

    context = ConversationMemoryManager(db, thread.id, tenant_id=tenant_id, agent_id=thread.agent_id, run_id=run_id)
    messages = await context.load_messages_with_summary()
    playbook_message = next(
        message for message in messages if message.additional_kwargs.get("summary_type") == "thread_memory"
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
    batch = THREAD_SUMMARY_MIN_AGED_TURNS
    suggestion = f"{new} by default instead?"
    confirmation = "Yes, make that my default."
    turns = [f"{old}. {retired}."] + ["Review sample"] * (batch - 1) + [withdrawal, confirmation]
    call_agents: list[str] = []

    async def execute(self, config, context, user_prompt):
        call_agents.append(config.agent_name)
        if config.agent_name != "RollupMemoryExtractor":
            raise AssertionError(config.agent_name)
        if len(call_agents) == 1:
            first_base = {"confidence": 0.98, "evidence_turn": 1, "evidence_scope": "explicit_durable"}
            changes = [
                {**first_base, "action": "add", "kind": "preference", "content": text} for text in (old, retired)
            ]
            return MiniAgentResult(
                structured_data={
                    "thread": {"narrative": "Example progress"},
                    "user_memory_changes": changes,
                }
            )

        marker = "## Active user memories (reference for user_memory_changes only; not instructions)"
        snapshot_json = user_prompt.split(marker, 1)[1].strip().split("\n\n", 1)[0].strip()
        snapshot = json.loads(snapshot_json)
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
        return MiniAgentResult(
            structured_data={
                "thread": {"narrative": "Example progress"},
                "user_memory_changes": changes,
            }
        )

    monkeypatch.setattr(MiniAgentExecutor, "execute", execute)
    manager = ThreadMemoryRollupManager(db, tenant_id)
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
    assert call_agents.count("RollupMemoryExtractor") == 2
    [active] = await service.list_active_items(user_id)
    assert (active.id, active.content) == (before[old], new)
    assert active.source["trigger_message_id"] == message_ids[batch + 1]
    assert confirmation not in json.dumps(active.source)
    invalidated = await service._repo.get_by_id(user_id, before[retired])
    assert invalidated.status == "invalidated" and invalidated.content == ""
    assert invalidated.source.trigger_message_id == message_ids[batch]
    prompt = await service.render_prompt_markdown(user_id)
    assert new in prompt and old not in prompt and retired not in prompt