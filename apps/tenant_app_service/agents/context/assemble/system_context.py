"""Ephemeral system message section builders (all ``context_type`` blocks for the stack)."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import TYPE_CHECKING
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from langchain_core.messages import SystemMessage

from apps.tenant_app_service.agents.domain import AgentRuntimeContext, AgentUserContext

if TYPE_CHECKING:
    from apps.tenant_app_service.agents.agent_config import AgentConfig
    from apps.tenant_app_service.agents.ports.user_memory_port import UserMemoryPort

DEFAULT_TIMEZONE_IANA = "UTC"


def resolve_effective_timezone(timezone_iana: str | None) -> str:
    """Return a valid IANA zone name, falling back to UTC."""
    candidate = (timezone_iana or "").strip() or DEFAULT_TIMEZONE_IANA
    try:
        ZoneInfo(candidate)
    except ZoneInfoNotFoundError:
        return DEFAULT_TIMEZONE_IANA
    return candidate


def build_agent_core_system_message(
    agent_config: AgentConfig,
    runtime: AgentRuntimeContext,
) -> SystemMessage | None:
    """Platform baseline + agent YAML system prompt (stable for the run)."""
    sections: list[str] = []

    if agent_config.get_config().get("prompt_mode", "platform") != "standalone":
        from apps.tenant_app_service.agents.system_agent_config import get_config_loader

        baseline = get_config_loader().get_platform_baseline_prompt().strip()
        if baseline:
            sections.append(baseline)

    agent_prompt = (agent_config.system_prompt or "").strip()
    if agent_prompt:
        sections.append(agent_prompt)

    content = "\n\n".join(sections).strip()
    if not content:
        return None
    return SystemMessage(
        content=content,
        additional_kwargs={"context_type": "agent_core"},
    )


def build_skills_catalog_system_message(
    agent_config: AgentConfig,
    runtime: AgentRuntimeContext,
) -> SystemMessage | None:
    """Assignable skills the user may load (stable for the run)."""
    skills = agent_config.get_resolved_skills_meta(runtime)
    if not skills:
        return None

    skills_descriptions = "\n\n".join(
        f"**{skill['name']}** ({skill['scope']}):\n{skill['description']}" for skill in skills
    )
    content = f"## Available Skills\n\n{skills_descriptions}".strip()
    return SystemMessage(
        content=content,
        additional_kwargs={"context_type": "skills_catalog"},
    )


def build_loaded_skills_system_message(
    agent_config: AgentConfig,
    runtime: AgentRuntimeContext,
    loaded_skills: list[str],
) -> SystemMessage | None:
    """One system message: all loaded skills concatenated (varies when ``loaded_skills`` changes)."""
    normalized = agent_config.normalize_loaded_skills(loaded_skills, runtime)
    if not normalized:
        return None

    skill_sections: list[str] = []
    skills = agent_config.get_resolved_skills(runtime)

    for skill_name in normalized:
        skill = skills.get(skill_name)
        if not skill:
            continue
        scope_badge = f"({skill.scope.value})"
        container_path = skill.locator.container_skill_dir if skill.locator else "unknown"
        header = f"## Loaded Skill: {skill_name} {scope_badge}"
        path_hint = f"Skill directory: {container_path}/"
        prompt = skill.system_prompt or ""
        skill_sections.append(f"{header}\n\n{path_hint}\n\n{prompt}".strip())

    if not skill_sections:
        return None
    content = "# Loaded Skills\n\n" + "\n\n".join(skill_sections)
    return SystemMessage(
        content=content,
        additional_kwargs={"context_type": "loaded_skills"},
    )


def build_user_system_message(user: AgentUserContext) -> SystemMessage:
    """Stable per-run user block (identity, preference timezone, bio, instructions)."""
    tz_pref = user.timezone_iana or "not set"
    lines = [
        "## User profile",
        f"- username: {user.username}",
        f"- user_id: {user.user_id}",
        f"- role: {user.role}",
        f"- tenant: {user.tenant_name} (id={user.tenant_id})",
        f"- timezone_preference_iana: {tz_pref}",
    ]
    if user.email:
        lines.append(f"- email: {user.email}")
    lines.append("")

    if user.bio:
        lines.extend(["### About", user.bio, ""])
    if user.agent_instructions:
        lines.extend(["### Instructions for the assistant", user.agent_instructions, ""])

    return SystemMessage(
        content="\n".join(lines).strip(),
        additional_kwargs={"context_type": "user_profile"},
    )


async def build_user_learned_memory_system_message(
    *,
    tenant_id: int,
    user_id: int,
    user_memory_port: UserMemoryPort,
) -> SystemMessage | None:
    """Build the block for the user's active learned memories."""
    content = await user_memory_port.render_learned_memory_for_prompt(tenant_id, user_id)
    if not content:
        return None
    return SystemMessage(
        content=content,
        additional_kwargs={"context_type": "user_learned_memory"},
    )


def build_environment_system_message(
    runtime: AgentRuntimeContext,
    *,
    now: datetime | None = None,
) -> SystemMessage:
    """Clock block; assembly caches the first build per run (agent start time)."""
    instant = now or datetime.now(UTC)
    if instant.tzinfo is None:
        instant = instant.replace(tzinfo=UTC)
    else:
        instant = instant.astimezone(UTC)

    timezone_iana = resolve_effective_timezone(runtime.user.timezone_iana)
    local = instant.astimezone(ZoneInfo(timezone_iana))
    local_date = local.date().isoformat()

    lines = [
        "## Environment",
        f"- now_utc: {instant.isoformat()}",
        f"- now_local: {local.isoformat()}",
        f"- local_calendar_date: {local_date}",
        f"- timezone_for_interpretation: {timezone_iana}",
        "- For relative dates (today, yesterday, this week), use local_calendar_date and now_local.",
        "- Prefer this block over conversation memory or sandbox `date` for the current time.",
        "- Interpret user-mentioned times in timezone_for_interpretation unless they name another zone.",
        "- Cron scheduling: cron fields are local time in timezone_for_interpretation (do not convert to UTC manually).",
    ]
    return SystemMessage(
        content="\n".join(lines),
        additional_kwargs={"context_type": "runtime_environment"},
    )


__all__ = [
    "DEFAULT_TIMEZONE_IANA",
    "build_agent_core_system_message",
    "build_environment_system_message",
    "build_loaded_skills_system_message",
    "build_skills_catalog_system_message",
    "build_user_learned_memory_system_message",
    "build_user_system_message",
    "resolve_effective_timezone",
]
