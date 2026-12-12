"""Tests for ephemeral system message assembly (:mod:`agents.context.assemble.stack`)."""

from unittest.mock import Mock, patch

import pytest
from langchain_core.messages import SystemMessage

from apps.tenant_app_service.agents.agent_base import AgentState
from apps.tenant_app_service.agents.agent_config import AgentConfig
from apps.tenant_app_service.agents.context.assemble.stack import (
    CACHE_AGENT_CORE,
    CACHE_ENVIRONMENT,
    CACHE_RUN_STARTED_AT,
    CACHE_SKILLS_CATALOG,
    CACHE_USER,
    build_ephemeral_system_messages,
)
from apps.tenant_app_service.agents.domain import AgentRuntimeContext, AgentTenantContext, AgentUserContext
from apps.tenant_app_service.agents.ports.user_memory_port import UserMemoryPort
from apps.tenant_app_service.agents.system_agent_config import load_yaml_agent_config

pytestmark = pytest.mark.asyncio

_BUILDER_PATCH_ROOT = "apps.tenant_app_service.agents.context.assemble.stack"


def _runtime(*, timezone_iana: str | None = "UTC") -> AgentRuntimeContext:
    return AgentRuntimeContext(
        tenant=AgentTenantContext(tenant_id=100, tenant_name="tenant-a", config={}),
        user=AgentUserContext(
            user_id=1,
            username="alice",
            role="admin",
            tenant_id=100,
            tenant_name="tenant-a",
            timezone_iana=timezone_iana,
        ),
        agent_id=-1,
        agent_name="Agent One",
        thread_id="100_1_-1",
        session_id="session-1",
    )


async def _stack(state: AgentState, runtime: AgentRuntimeContext, loaded_skills: list[str] | None = None):
    return await build_ephemeral_system_messages(
        state=state,
        agent_config=AgentConfig(load_yaml_agent_config(-1)),
        runtime=runtime,
        loaded_skills=loaded_skills or [],
    )


def _context_types(messages: list[SystemMessage]) -> list[str]:
    return [(m.additional_kwargs or {}).get("context_type") for m in messages]


async def test_ephemeral_stack_includes_user_and_environment():
    state: AgentState = {"messages": [], "loop_count": 0, "tool_call_counts": {}}
    runtime = _runtime(timezone_iana="Asia/Shanghai")
    messages = await _stack(state, runtime)
    contents = [m.content for m in messages]

    assert "user_learned_memory" not in _context_types(messages)
    assert any("## User profile" in c for c in contents)
    assert any("## Environment" in c for c in contents)
    assert any("timezone_for_interpretation: Asia/Shanghai" in c for c in contents)
    assert any("local_calendar_date:" in c for c in contents)
    assert CACHE_USER in state.get("system_prompt_cache", {})


async def test_ephemeral_stack_environment_defaults_timezone_to_utc():
    state: AgentState = {"messages": [], "loop_count": 0, "tool_call_counts": {}}
    runtime = _runtime(timezone_iana=None)
    contents = [m.content for m in await _stack(state, runtime)]

    assert any("timezone_for_interpretation: UTC" in c for c in contents)


async def test_cache_miss_populates_stable_keys_on_first_build():
    state: AgentState = {"messages": [], "loop_count": 0, "tool_call_counts": {}}
    runtime = _runtime()
    await _stack(state, runtime)

    cache = state["system_prompt_cache"]
    assert CACHE_AGENT_CORE in cache
    assert CACHE_USER in cache
    assert CACHE_ENVIRONMENT in cache
    assert CACHE_RUN_STARTED_AT in cache
    assert cache[CACHE_AGENT_CORE]
    assert cache[CACHE_USER]


async def test_cache_hit_reuses_stable_sections_on_second_build():
    state: AgentState = {"messages": [], "loop_count": 0, "tool_call_counts": {}}
    runtime = _runtime()
    agent_config = AgentConfig(load_yaml_agent_config(-1))

    with (
        patch(f"{_BUILDER_PATCH_ROOT}.build_agent_core_system_message") as core_build,
        patch(f"{_BUILDER_PATCH_ROOT}.build_user_system_message") as user_build,
        patch(f"{_BUILDER_PATCH_ROOT}.build_environment_system_message") as env_build,
    ):
        core_build.return_value = SystemMessage(
            content="agent core",
            additional_kwargs={"context_type": "agent_core"},
        )
        user_build.return_value = SystemMessage(
            content="user block",
            additional_kwargs={"context_type": "user_profile"},
        )
        env_build.return_value = SystemMessage(
            content="## Environment\n- now_utc: fixed",
            additional_kwargs={"context_type": "runtime_environment"},
        )

        first = await build_ephemeral_system_messages(
            state=state,
            agent_config=agent_config,
            runtime=runtime,
            loaded_skills=[],
        )
        second = await build_ephemeral_system_messages(
            state=state,
            agent_config=agent_config,
            runtime=runtime,
            loaded_skills=[],
        )

    assert core_build.call_count == 1
    assert user_build.call_count == 1
    assert env_build.call_count == 1
    assert first[0].content == second[0].content
    assert first[-1].content == second[-1].content


async def test_skill_set_change_rebuilds_only_loaded_skills_section():
    state: AgentState = {"messages": [], "loop_count": 0, "tool_call_counts": {}}
    runtime = _runtime()
    agent_config = AgentConfig(load_yaml_agent_config(-1))

    def _loaded_message(_config, _runtime, skills: list[str]) -> SystemMessage:
        label = ",".join(sorted(skills))
        return SystemMessage(
            content=f"# Loaded Skills\n\n{label}",
            additional_kwargs={"context_type": "loaded_skills"},
        )

    with (
        patch(f"{_BUILDER_PATCH_ROOT}.build_agent_core_system_message") as core_build,
        patch(f"{_BUILDER_PATCH_ROOT}.build_user_system_message") as user_build,
        patch(f"{_BUILDER_PATCH_ROOT}.build_environment_system_message") as env_build,
        patch(
            f"{_BUILDER_PATCH_ROOT}.build_loaded_skills_system_message",
            side_effect=_loaded_message,
        ) as loaded_build,
    ):
        core_build.return_value = SystemMessage(
            content="core",
            additional_kwargs={"context_type": "agent_core"},
        )
        user_build.return_value = SystemMessage(
            content="user",
            additional_kwargs={"context_type": "user_profile"},
        )
        env_build.return_value = SystemMessage(
            content="env",
            additional_kwargs={"context_type": "runtime_environment"},
        )

        with_a = await build_ephemeral_system_messages(
            state=state,
            agent_config=agent_config,
            runtime=runtime,
            loaded_skills=["skill_a"],
        )
        with_ab = await build_ephemeral_system_messages(
            state=state,
            agent_config=agent_config,
            runtime=runtime,
            loaded_skills=["skill_a", "skill_b"],
        )
        with_a_again = await build_ephemeral_system_messages(
            state=state,
            agent_config=agent_config,
            runtime=runtime,
            loaded_skills=["skill_a"],
        )

    assert core_build.call_count == 1
    assert user_build.call_count == 1
    assert env_build.call_count == 1
    # skill_a → skill_a+skill_b (miss) → skill_a (miss after prune dropped prior skill_a entry)
    assert loaded_build.call_count == 3

    cache = state["system_prompt_cache"]
    assert cache["loaded_skills:skill_a"] == "# Loaded Skills\n\nskill_a"
    assert "loaded_skills:skill_a,skill_b" not in cache
    assert [k for k in cache if k.startswith("loaded_skills:")] == ["loaded_skills:skill_a"]

    for messages in (with_a, with_ab, with_a_again):
        assert messages[_context_types(messages).index("runtime_environment")].content == "env"
    assert with_a[0].content == with_ab[0].content
    assert with_a[-1].content == "# Loaded Skills\n\nskill_a"
    assert with_ab[-1].content == "# Loaded Skills\n\nskill_a,skill_b"
    assert with_a_again[-1].content == with_a[-1].content


async def test_loaded_skills_cache_hit_on_same_skill_set():
    state: AgentState = {"messages": [], "loop_count": 0, "tool_call_counts": {}}
    runtime = _runtime()
    agent_config = AgentConfig(load_yaml_agent_config(-1))

    with patch(
        f"{_BUILDER_PATCH_ROOT}.build_loaded_skills_system_message",
        return_value=SystemMessage(
            content="loaded-once",
            additional_kwargs={"context_type": "loaded_skills"},
        ),
    ) as loaded_build:
        await build_ephemeral_system_messages(
            state=state,
            agent_config=agent_config,
            runtime=runtime,
            loaded_skills=["skill_a"],
        )
        await build_ephemeral_system_messages(
            state=state,
            agent_config=agent_config,
            runtime=runtime,
            loaded_skills=["skill_a"],
        )

    assert loaded_build.call_count == 1
    assert state["system_prompt_cache"]["loaded_skills:skill_a"] == "loaded-once"


async def test_full_context_type_order_with_learned_memory_and_loaded_skills():
    state: AgentState = {"messages": [], "loop_count": 0, "tool_call_counts": {}}
    runtime = _runtime()
    agent_config = AgentConfig(load_yaml_agent_config(-1))
    loaded_stub = SystemMessage(
        content="# Loaded Skills\n\nstub",
        additional_kwargs={"context_type": "loaded_skills"},
    )
    memory_port = Mock(spec=UserMemoryPort)
    memory_port.render_learned_memory_for_prompt.return_value = "# Learned user context\n\n- Use metric units"
    with patch(
        f"{_BUILDER_PATCH_ROOT}.build_loaded_skills_system_message",
        return_value=loaded_stub,
    ):
        messages = await build_ephemeral_system_messages(
            state=state,
            agent_config=agent_config,
            runtime=runtime,
            loaded_skills=["skill_a"],
            user_memory_port=memory_port,
        )

    types = _context_types(messages)
    assert types[-4:] == ["user_profile", "user_learned_memory", "runtime_environment", "loaded_skills"]
    assert "Use metric units" in messages[-3].content
    memory_port.render_learned_memory_for_prompt.assert_awaited_once_with(
        runtime.tenant.tenant_id, runtime.user.user_id
    )
    assert types.index("agent_core") < types.index("user_profile")
    if CACHE_SKILLS_CATALOG in state["system_prompt_cache"] and state["system_prompt_cache"][CACHE_SKILLS_CATALOG]:
        assert types.index("skills_catalog") < types.index("user_profile")


async def test_prune_stale_loaded_skills_cache_keys():
    state: AgentState = {"messages": [], "loop_count": 0, "tool_call_counts": {}}
    runtime = _runtime()
    agent_config = AgentConfig(load_yaml_agent_config(-1))

    with patch(
        f"{_BUILDER_PATCH_ROOT}.build_loaded_skills_system_message",
        side_effect=lambda _c, _r, skills: SystemMessage(
            content=",".join(sorted(skills)),
            additional_kwargs={"context_type": "loaded_skills"},
        ),
    ):
        await build_ephemeral_system_messages(
            state=state,
            agent_config=agent_config,
            runtime=runtime,
            loaded_skills=["a", "b"],
        )
        await build_ephemeral_system_messages(
            state=state,
            agent_config=agent_config,
            runtime=runtime,
            loaded_skills=["a"],
        )

    cache = state["system_prompt_cache"]
    assert "loaded_skills:a,b" not in cache
    assert cache.get("loaded_skills:a") == "a"


async def test_ephemeral_stack_is_identical_across_loops():
    state: AgentState = {"messages": [], "loop_count": 0, "tool_call_counts": {}}
    runtime = _runtime()

    first = await _stack(state, runtime)
    second = await _stack(state, runtime)

    assert len(first) == len(second)
    for left, right in zip(first, second, strict=True):
        assert left.content == right.content

    cache = state["system_prompt_cache"]
    assert CACHE_ENVIRONMENT in cache
    assert CACHE_RUN_STARTED_AT in cache
    env_msg = next(m for m in second if (m.additional_kwargs or {}).get("context_type") == "runtime_environment")
    assert env_msg.content == cache[CACHE_ENVIRONMENT]

    for msg in first:
        if "## User profile" in msg.content:
            assert "now_utc:" not in msg.content
