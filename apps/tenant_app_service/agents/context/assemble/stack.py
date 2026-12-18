"""Orchestrate ephemeral system messages: order, cache policy, and prompt-layer map.

Section **builders** live in :mod:`system_context` (what each block contains).
This module decides **which** blocks are included, in **what order**, and what is
**cached** on graph ``state["system_prompt_cache"]`` for the duration of one agent run.

Prompt layers (where content comes from)
------------------------------------------

**Ephemeral system prefix** (built here; not stored in ``state["messages"]``):

1. ``agent_core`` — platform baseline + agent YAML
2. ``skills_catalog`` — assignable skills (optional)
3. ``user_profile`` — tenant user identity + bio + instructions
4. ``user_learned_memory`` — durable per-user memories (optional)
5. ``runtime_environment`` — wall clock frozen at first LLM call in the run
6. ``loaded_skills`` — active skill instructions (optional; **last** system block — set may change mid-run)

**Conversation body** (in ``state["messages"]``; shaped by :class:`~apps.tenant_app_service.agents.context.assemble.turn.PromptContextBuilder`):

- **Pinned (Layer A)** — thread summary, main-line turns, trigger human; not trimmed away
- **Run transcript (Layer B)** — this run's AI/tool rows; trim, compress, in-run summary

**Ad hoc system** (still ephemeral, appended by :class:`~apps.tenant_app_service.agents.agent_base.AgentBase` after this stack):

- Finalize / tool-limit instructions on the last LLM turns

Cache keys (``system_prompt_cache``)
------------------------------------

| Key | Invalidates when |
| --- | --- |
| ``agent_core`` | Never within a run |
| ``skills_catalog`` | Never within a run |
| ``loaded_skills:{sorted names}`` | Skill load/unload changes the set (stale keys pruned each build) |
| ``user`` | Never within a run (profile loaded at turn start) |
| ``user_learned_memory`` | Never within a run |
| ``environment`` | Never within a run (anchored at first ``llm_call``) |
| ``run_started_at`` | ISO timestamp used for environment (metadata) |
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any

from langchain_core.messages import SystemMessage

from apps.tenant_app_service.agents.context.assemble.system_context import (
    build_agent_core_system_message,
    build_environment_system_message,
    build_loaded_skills_system_message,
    build_skills_catalog_system_message,
    build_user_learned_memory_system_message,
    build_user_system_message,
)
from apps.tenant_app_service.agents.domain import AgentRuntimeContext

if TYPE_CHECKING:
    from apps.tenant_app_service.agents.agent_config import AgentConfig
    from apps.tenant_app_service.agents.ports.user_memory_port import UserMemoryPort

CACHE_AGENT_CORE = "agent_core"
CACHE_SKILLS_CATALOG = "skills_catalog"
CACHE_USER = "user"
_CACHE_USER_LEARNED_MEMORY = "user_learned_memory"
CACHE_ENVIRONMENT = "environment"
CACHE_RUN_STARTED_AT = "run_started_at"


def _loaded_skills_cache_key(loaded_skills: list[str]) -> str:
    skills_key = ",".join(sorted(loaded_skills))
    return f"loaded_skills:{skills_key}"


def _prune_stale_loaded_skills_cache(cache: dict[str, str], active_key: str) -> None:
    """Drop prior ``loaded_skills:*`` entries when the active skill set changes."""
    prefix = "loaded_skills:"
    for key in list(cache):
        if key.startswith(prefix) and key != active_key:
            del cache[key]


def _context_type_for_cache_key(key: str) -> str:
    if key == CACHE_USER:
        return "user_profile"
    if key == CACHE_ENVIRONMENT:
        return "runtime_environment"
    if key.startswith("loaded_skills:"):
        return "loaded_skills"
    return key


def _ensure_cache(state: dict[str, Any]) -> dict[str, str]:
    cache = state.get("system_prompt_cache")
    if cache is None:
        cache = {}
        state["system_prompt_cache"] = cache
    return cache


def _message_from_cached_content(content: str, *, context_type: str) -> SystemMessage:
    return SystemMessage(
        content=content,
        additional_kwargs={"context_type": context_type},
    )


def _cache_section(
    cache: dict[str, str],
    key: str,
    factory,
) -> SystemMessage | None:
    if key in cache:
        stored = cache[key]
        return _message_from_cached_content(stored, context_type=_context_type_for_cache_key(key)) if stored else None

    message = factory()
    if message is None or not message.content.strip():
        cache[key] = ""
        return None
    cache[key] = message.content
    context_type = (message.additional_kwargs or {}).get("context_type", key)
    return _message_from_cached_content(message.content, context_type=str(context_type))


async def build_ephemeral_system_messages(
    *,
    state: dict[str, Any],
    agent_config: AgentConfig,
    runtime: AgentRuntimeContext,
    loaded_skills: list[str],
    user_memory_port: UserMemoryPort | None = None,
) -> list[SystemMessage]:
    """Build ordered ephemeral system messages for one ``llm_call`` (with per-run cache)."""
    cache = _ensure_cache(state)
    messages: list[SystemMessage] = []

    for key, factory in (
        (CACHE_AGENT_CORE, lambda: build_agent_core_system_message(agent_config, runtime)),
        (CACHE_SKILLS_CATALOG, lambda: build_skills_catalog_system_message(agent_config, runtime)),
        (CACHE_USER, lambda: build_user_system_message(runtime.user)),
    ):
        section = _cache_section(cache, key, factory)
        if section is not None:
            messages.append(section)

    anchor = datetime.now(UTC) if CACHE_ENVIRONMENT not in cache else None
    if user_memory_port is not None:
        if _CACHE_USER_LEARNED_MEMORY not in cache:
            memory = await build_user_learned_memory_system_message(
                tenant_id=runtime.tenant.tenant_id,
                user_id=runtime.user.user_id,
                user_memory_port=user_memory_port,
            )
            cache[_CACHE_USER_LEARNED_MEMORY] = memory.content if memory is not None else ""
        if memory_content := cache[_CACHE_USER_LEARNED_MEMORY]:
            messages.append(_message_from_cached_content(memory_content, context_type="user_learned_memory"))

    if anchor is not None:
        cache[CACHE_RUN_STARTED_AT] = anchor.isoformat()
        cache[CACHE_ENVIRONMENT] = build_environment_system_message(runtime, now=anchor).content

    env_content = cache.get(CACHE_ENVIRONMENT, "")
    if env_content:
        messages.append(
            _message_from_cached_content(env_content, context_type="runtime_environment"),
        )

    loaded_key = _loaded_skills_cache_key(loaded_skills)
    _prune_stale_loaded_skills_cache(cache, loaded_key)
    loaded_section = _cache_section(
        cache,
        loaded_key,
        lambda: build_loaded_skills_system_message(agent_config, runtime, loaded_skills),
    )
    if loaded_section is not None:
        messages.append(loaded_section)

    return messages


__all__ = [
    "CACHE_AGENT_CORE",
    "CACHE_ENVIRONMENT",
    "CACHE_RUN_STARTED_AT",
    "CACHE_SKILLS_CATALOG",
    "CACHE_USER",
    "build_ephemeral_system_messages",
]
