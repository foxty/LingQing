"""Tests for ``agents.context.assemble.system_context`` section builders."""

from datetime import UTC, datetime

from apps.tenant_app_service.agents.domain import AgentRuntimeContext, AgentTenantContext, AgentUserContext
from apps.tenant_app_service.agents.context.assemble.system_context import (
    build_environment_system_message,
    build_user_system_message,
    resolve_effective_timezone,
)


def test_resolve_effective_timezone_defaults_and_validates():
    assert resolve_effective_timezone(None) == "UTC"
    assert resolve_effective_timezone("Asia/Shanghai") == "Asia/Shanghai"
    assert resolve_effective_timezone("Not/AZone") == "UTC"


def test_build_environment_system_message_uses_user_timezone_for_local_date():
    runtime = AgentRuntimeContext(
        tenant=AgentTenantContext(tenant_id=100, tenant_name="tenant-a", config={}),
        user=AgentUserContext(
            user_id=1,
            username="alice",
            role="admin",
            tenant_id=100,
            tenant_name="tenant-a",
            timezone_iana="Asia/Shanghai",
        ),
        agent_id=-1,
        agent_name="Agent One",
        thread_id="100_1_-1",
        session_id="session-1",
    )
    fixed = datetime(2026, 11, 27, 13, 59, 0, tzinfo=UTC)
    message = build_environment_system_message(runtime, now=fixed).content

    assert "timezone_for_interpretation: Asia/Shanghai" in message
    assert "local_calendar_date: 2026-11-27" in message
    assert "alice" not in message


def test_build_environment_system_message_falls_back_to_utc_when_timezone_missing():
    runtime = AgentRuntimeContext(
        tenant=AgentTenantContext(tenant_id=1, tenant_name="t", config={}),
        user=AgentUserContext(
            user_id=2,
            username="bob",
            role="member",
            tenant_id=1,
            tenant_name="t",
        ),
        agent_id=-1,
        agent_name="Agent One",
        thread_id="1_2_-1",
        session_id="s",
    )
    fixed = datetime(2026, 1, 1, 0, 0, 0, tzinfo=UTC)
    message = build_environment_system_message(runtime, now=fixed).content

    assert "timezone_for_interpretation: UTC" in message
    assert "local_calendar_date: 2026-01-01" in message


def test_user_system_message_omits_empty_bio_and_instructions():
    user = AgentUserContext(
        user_id=1,
        username="ana",
        role="member",
        tenant_id=9,
        tenant_name="t",
        timezone_iana="UTC",
    )
    content = build_user_system_message(user).content
    assert "## User profile" in content
    assert "username: ana" in content
    assert "About" not in content
    assert "Instructions for the assistant" not in content


def test_user_system_message_includes_bio_and_instructions():
    user = AgentUserContext(
        user_id=1,
        username="ana",
        role="member",
        tenant_id=9,
        tenant_name="t",
        timezone_iana="UTC",
        email="a@example.com",
        bio="Data analyst on the revenue team.",
        agent_instructions="Use USD; be concise.",
    )
    content = build_user_system_message(user).content
    assert "Data analyst" in content
    assert "USD" in content
    assert "email: a@example.com" in content