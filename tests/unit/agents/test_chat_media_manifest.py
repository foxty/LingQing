from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage

from apps.tenant_app_service.agents.agent_base import AgentBase
from apps.tenant_app_service.agents.domain import PromptContextStats
from apps.tenant_app_service.agents.ports.harness_ports import HarnessPorts
from apps.shared.media_processing.chat_manifest import MediaManifestEntry, manifest_entry_from_ids

from apps.tenant_app_service.agents.context.assemble.media_manifest import attach_media_manifest
from apps.tenant_app_service.agent_catalog.domain import MULTIMEDIA_TOOL_NAMES


def _media_tools():
    return [SimpleNamespace(name=name) for name in MULTIMEDIA_TOOL_NAMES]


@pytest.fixture
def mock_port():
    port = SimpleNamespace(
        load_trigger_ingress_media_parts=AsyncMock(return_value=[]),
        is_run_cancelled=AsyncMock(return_value=False),
    )
    return port


@pytest.mark.asyncio
async def test_prompt_inserts_manifest_only_for_exact_trigger(agent_runtime, mock_port):
    trigger = str(uuid4())
    file_id = uuid4()
    image_id = uuid4()
    agent_runtime.trigger_message_id = trigger
    mock_port.load_trigger_ingress_media_parts.return_value = [
        manifest_entry_from_ids(
            tenant_id=agent_runtime.tenant.tenant_id,
            thread_id=agent_runtime.thread_id,
            media_id=image_id,
            filename="do not trust this.png",
            mime_type="image/png",
            kind="image",
        ),
        manifest_entry_from_ids(
            tenant_id=agent_runtime.tenant.tenant_id,
            thread_id=agent_runtime.thread_id,
            media_id=file_id,
            filename="test_notes.txt",
            mime_type="text/plain",
            kind="file",
        ),
    ]
    config = {
        "configurable": {
            "run_id": "run-test",
            "agent_run_port": mock_port,
            "trigger_message_id": trigger,
        }
    }
    messages = [HumanMessage(id=str(uuid4()), content="Earlier"), HumanMessage(id=trigger, content="Current")]
    hydrated = await attach_media_manifest(
        messages, config=config, runtime=agent_runtime, tools=_media_tools()
    )

    assert hydrated[0] is messages[0]
    manifest = hydrated[1]
    assert isinstance(manifest, SystemMessage)
    assert "file_ref=tenants/t3/media/chat/threads/" in manifest.content
    assert "filename=test_notes.txt type=file mime=text/plain" in manifest.content
    assert "filename=do not trust this.png type=image mime=image/png" in manifest.content
    assert "on this human message" in manifest.content
    assert hydrated[-1] is messages[-1]
    mock_port.load_trigger_ingress_media_parts.assert_awaited_once()


@pytest.mark.asyncio
async def test_manifest_skips_when_multimedia_tools_disabled(agent_runtime, mock_port):
    trigger = str(uuid4())
    agent_runtime.trigger_message_id = trigger
    mock_port.load_trigger_ingress_media_parts.return_value = [
        manifest_entry_from_ids(
            tenant_id=agent_runtime.tenant.tenant_id,
            thread_id=agent_runtime.thread_id,
            media_id=uuid4(),
            filename="test.png",
            mime_type="image/png",
            kind="image",
        )
    ]
    config = {
        "configurable": {
            "run_id": "run-test",
            "agent_run_port": mock_port,
            "trigger_message_id": trigger,
        }
    }
    messages = [HumanMessage(id=trigger, content="Current")]
    no_media_tools = [SimpleNamespace(name="search_documents")]
    hydrated = await attach_media_manifest(
        messages, config=config, runtime=agent_runtime, tools=no_media_tools
    )
    assert hydrated == messages
    mock_port.load_trigger_ingress_media_parts.assert_not_awaited()


@pytest.mark.asyncio
async def test_manifest_skips_without_agent_run_port(agent_runtime, monkeypatch):
    agent_runtime.trigger_message_id = str(uuid4())
    trigger = agent_runtime.trigger_message_id
    messages = [HumanMessage(id=trigger, content="Current")]
    assert await attach_media_manifest(messages, config={"configurable": {}}, runtime=agent_runtime) == messages


@pytest.mark.asyncio
async def test_prompt_does_not_fall_back_to_last_human(agent_runtime, mock_port):
    agent_runtime.trigger_message_id = "omitted_from_prompt"
    messages = [HumanMessage(id=str(uuid4()), content="Current")]
    config = {"configurable": {"run_id": "r", "agent_run_port": mock_port}}
    assert await attach_media_manifest(messages, config=config, runtime=agent_runtime) == messages
    mock_port.load_trigger_ingress_media_parts.assert_not_awaited()


@pytest.mark.asyncio
async def test_llm_call_leaves_resume_state_byte_free(agent_runtime, mock_port, monkeypatch):
    agent_runtime.trigger_message_id = str(uuid4())
    image_id = uuid4()
    trigger = HumanMessage(id=agent_runtime.trigger_message_id, content="Current")
    messages = [trigger, AIMessage(content="Earlier reply")]
    mock_port.load_trigger_ingress_media_parts.return_value = [
        manifest_entry_from_ids(
            tenant_id=agent_runtime.tenant.tenant_id,
            thread_id=agent_runtime.thread_id,
            media_id=image_id,
            filename="test.png",
            mime_type="image/png",
            kind="image",
        )
    ]
    agent = AgentBase({"agent_id": agent_runtime.agent_id})
    model = SimpleNamespace(ainvoke=AsyncMock(return_value=AIMessage(content="Response")))
    monkeypatch.setattr(agent._model_binding_manager, "get_or_create", AsyncMock(return_value=model))

    async def fake_prepare(
        *,
        conversation_messages,
        system_messages,
        config,
        db,
        runtime,
        tools,
        agent_run_port,
    ):
        prepared = [*system_messages, *conversation_messages]
        hydrated = await attach_media_manifest(
            prepared, config=config, runtime=runtime, tools=_media_tools()
        )
        return hydrated, set(), PromptContextStats()

    monkeypatch.setattr(agent._context_builder, "prepare_for_llm_turn", fake_prepare)
    monkeypatch.setattr(
        "apps.tenant_app_service.agents.context.assemble.turn.resolve_harness_ports",
        lambda cfg: HarnessPorts(
            agent_run_port=(cfg.get("configurable") or {}).get("agent_run_port"),
            user_memory_port=None,
        ),
    )
    config = {
        "configurable": {
            "runtime": agent_runtime.model_dump(),
            "skip_load_history": True,
            "db_session": AsyncMock(),
            "run_id": "run-test",
            "agent_run_port": mock_port,
        }
    }

    update = await agent._llm_call({"messages": messages, "loop_count": 1, "tool_call_counts": {}}, config)

    prompt = model.ainvoke.await_args.args[0]
    private = "data:image/png;base64,ZGVtbw=="
    assert private not in repr(prompt)
    assert private not in repr(update)
    assert any(isinstance(message, SystemMessage) and str(image_id) in message.content for message in prompt)
    assert update["messages"][0] is trigger
    assert update["messages"][-1].content == "Response"