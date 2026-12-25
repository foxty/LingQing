from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import UUID, uuid4

import pytest

from apps.shared.media.chat_paths import chat_media_file_ref
from apps.shared.media_processing.service import MediaProcessingService
from apps.tenant_app_service.agents.tools.media.trigger_access import TriggerMedia, load_thread_pinned_media
from apps.tenant_app_service.agents.ports.run_scope import AgentRunScope
from apps.tenant_app_service.agents.ports.trigger_media import TriggerMediaReference


@pytest.mark.asyncio
async def test_media_access_requires_thread_owned_pin_and_matching_kind(agent_runtime, monkeypatch):
    trigger = str(uuid4())
    valid_id, unpinned, wrong_actor, wrong_kind, absent_id = (str(uuid4()) for _ in range(5))

    def asset(**updates):
        filename = updates.get("filename", "test_report.txt")
        media_id = updates.get("id", str(uuid4()))
        base = {
            "id": media_id,
            "pinned_message_id": str(uuid4()),
            "created_by": agent_runtime.user.user_id,
            "kind": "file",
            "mime_type": "text/plain",
            "filename": filename,
            "size_bytes": 4,
            "storage_ref": chat_media_file_ref(
                tenant_id=agent_runtime.tenant.tenant_id,
                thread_id=agent_runtime.thread_id,
                media_id=str(media_id),
                filename=filename,
            ),
        }
        base.update(updates)
        return SimpleNamespace(**base)

    get = AsyncMock(
        side_effect=[
            asset(),
            asset(pinned_message_id=None),
            asset(created_by=9),
            asset(kind="image"),
            None,
        ]
    )
    monkeypatch.setattr(MediaProcessingService, "get", get)
    run_id = str(uuid4())
    load = AsyncMock(
        return_value=[
            TriggerMediaReference(UUID(media_id), "file")
            for media_id in (valid_id, unpinned, wrong_actor, wrong_kind, absent_id)
        ]
    )
    config = {
        "configurable": {
            "trigger_message_id": trigger,
            "run_id": run_id,
            "db_session": SimpleNamespace(),
            "agent_run_port": SimpleNamespace(load_thread_media_references=load),
        }
    }

    [part] = await load_thread_pinned_media(config, agent_runtime)
    assert (part.media_id, part.filename) == (valid_id, "test_report.txt")
    assert all(call.args[:2] == (agent_runtime.tenant.tenant_id, agent_runtime.thread_id) for call in get.await_args_list)
    load.assert_awaited_once_with(
        AgentRunScope(agent_runtime.tenant.tenant_id, agent_runtime.thread_id, run_id, agent_runtime.agent_id),
        user_id=agent_runtime.user.user_id,
    )

    config["configurable"].pop("run_id")
    assert await load_thread_pinned_media(config, agent_runtime) == []
    config["configurable"]["run_id"] = run_id
    agent_runtime.trigger_message_id = "conflicting"
    load.return_value = [TriggerMediaReference(UUID(valid_id), "file")]
    get.side_effect = [asset()]
    [still_loaded] = await load_thread_pinned_media(config, agent_runtime)
    assert still_loaded.media_id == valid_id
    agent_runtime.trigger_message_id = None
    agent_runtime.user.tenant_id = 4
    assert await load_thread_pinned_media(config, agent_runtime) == []
    assert load.await_count == 2