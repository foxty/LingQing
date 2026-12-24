from uuid import uuid4

import pytest

from apps.shared.media_processing.authorized_ref import AuthorizedMediaRef
from apps.tenant_app_service.agents.domain import AgentRuntimeContext, AgentTenantContext, AgentUserContext
from apps.tenant_app_service.agents.tools.media.trigger_access import TriggerMedia


@pytest.fixture
def agent_runtime():
    return AgentRuntimeContext(
        tenant=AgentTenantContext(3, "test_tenant", {}),
        user=AgentUserContext(19, "test_user", "member", 3, "test_tenant"),
        agent_id=11,
        agent_name="test_agent",
        thread_id=f"thread_{uuid4()}",
        session_id=str(uuid4()),
    )


def trigger_media(
    agent_runtime,
    media_id: str,
    kind: str,
    mime: str,
    filename: str,
    size: int,
    read,
    *,
    pinned_message_id: str | None = "msg_test",
):
    access = AuthorizedMediaRef(agent_runtime.tenant.tenant_id, agent_runtime.thread_id, media_id)
    return TriggerMedia(media_id, kind, mime, filename, size, pinned_message_id, read, access)