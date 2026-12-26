import pytest

from apps.shared.common.file_ref import AgentFileRefError, parse_agent_file_ref, reject_bare_uuid
from apps.shared.media.chat_paths import chat_media_file_ref


def test_reject_bare_uuid():
    with pytest.raises(AgentFileRefError):
        reject_bare_uuid("8318f819-0000-4000-8000-000000000001")


def test_parse_workspace_relative():
    parsed = parse_agent_file_ref(file_ref="threads/run/out.html", tenant_id=3, user_id=9)
    assert parsed.source == "workspace"
    assert parsed.workspace_relative == "threads/run/out.html"
    assert parsed.canonical_ref == "threads/run/out.html"


def test_parse_workspace_alias():
    parsed = parse_agent_file_ref(file_ref="/workspace/notes.md", tenant_id=3, user_id=9)
    assert parsed.workspace_relative == "notes.md"


def test_parse_chat_media_key():
    key = chat_media_file_ref(
        tenant_id=3,
        thread_id="thread_abc",
        media_id="8318f819-0000-4000-8000-000000000001",
        filename="a.html",
    )
    parsed = parse_agent_file_ref(file_ref=key, tenant_id=3, user_id=9)
    assert parsed.source == "media"
    assert parsed.thread_id == "thread_abc"
    assert parsed.media_id == "8318f819-0000-4000-8000-000000000001"


def test_parse_rejects_wrong_tenant():
    key = chat_media_file_ref(
        tenant_id=99,
        thread_id="thread_abc",
        media_id="8318f819-0000-4000-8000-000000000001",
        filename="a.html",
    )
    with pytest.raises(AgentFileRefError):
        parse_agent_file_ref(file_ref=key, tenant_id=3, user_id=9)