"""Domain models for custom agent catalog."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from apps.shared.common.domain.base_domain_model import BaseDomainModel
from apps.shared.media_processing.domain import MediaKind
from apps.tenant_app_service.agent_catalog.memory import (
    CONFIG_KEY_MAX_LOOP_ITERATIONS,
    CONFIG_KEY_MEMORY,
    CONFIG_KEY_MODEL_PROFILE_ID,
    AgentMemory,
)

SYSTEM_AGENT_ONE_ID = -1
SYSTEM_AGENT_ONE_NAME = "Agent One"

MULTIMEDIA_TOOL_NAMES: tuple[str, ...] = (
    "list_thread_media",
    "parse_document",
    "parse_image",
    "parse_audio",
)
MULTIMEDIA_TOOL_NAMES_FROZEN = frozenset(MULTIMEDIA_TOOL_NAMES)

KIND_PARSE_TOOLS: dict[MediaKind, str] = {
    "file": "parse_document",
    "image": "parse_image",
    "audio": "parse_audio",
}

CORE_SKILL_TOOLS = ("load_skill", "unload_skill", "read_skill_file")
KNOWLEDGE_TOOLS = ("search_documents", "retrieve_resource_context")
DATA_SOURCE_TOOLS = ("list_data_sources", "search_data_assets", "retrieve_resource_context")
API_CONNECTOR_TOOLS = (
    "search_apis",
    "retrieve_resource_context",
    "get_api_connector_info",
    "get_api_operation_detail",
    "call_external_api",
)
SCHEDULER_TOOLS = (
    "list_scheduled_tasks",
    "get_scheduled_task",
    "schedule_task",
    "update_scheduled_task",
    "cancel_scheduled_task",
)
REPORT_TOOLS = (
    "list_reports",
    "create_report",
    "get_report",
    "update_report",
    "publish_workspace_report",
    "workspace_publish_status",
)
WORKSPACE_TOOLS = (
    "run_bash_script",
    "list_user_workspace_files",
    "grep_user_workspace",
    "read_user_workspace_file",
    "write_user_workspace_file",
    "patch_user_workspace_file",
)
PLATFORM_CAPABILITY_WORKSPACE = "workspace"
PLATFORM_CAPABILITY_TOOLS: dict[str, tuple[str, ...]] = {
    PLATFORM_CAPABILITY_WORKSPACE: WORKSPACE_TOOLS,
}
VALID_PLATFORM_CAPABILITIES = frozenset(PLATFORM_CAPABILITY_TOOLS)


def platform_capability_tool_names(platform_capabilities: list[str] | None) -> list[str]:
    """Expand enabled platform capabilities to their always-on tool names."""
    names: list[str] = []
    seen: set[str] = set()
    for capability in platform_capabilities or []:
        if capability not in VALID_PLATFORM_CAPABILITIES:
            continue
        for name in PLATFORM_CAPABILITY_TOOLS.get(capability, ()):
            if name in seen:
                continue
            seen.add(name)
            names.append(name)
    return names


def sorted_platform_capabilities() -> list[str]:
    """Stable catalog order for platform capability ids."""
    return sorted(VALID_PLATFORM_CAPABILITIES)


SHAREABLE_SKILL_SCOPES = frozenset({"builtin", "tenant"})
PERSONAL_SKILL_SCOPE = "personal"


@dataclass(frozen=True)
class AssignableSkill:
    """Skill snapshot supplied by the skills boundary. No skills-module types."""

    name: str
    description: str = ""
    scope: str = "builtin"
    tools: tuple[str, ...] = ()

    @property
    def is_shareable(self) -> bool:
        return self.scope in SHAREABLE_SKILL_SCOPES


def derive_tool_names(
    *,
    skills: list[str],
    knowledge_base_ids: list[int],
    data_source_ids: list[int],
    api_connector_ids: list[int],
    platform_capabilities: list[str] | None = None,
) -> list[str]:
    """Always-on tools from assigned skills, attached resources, and platform capabilities.

    Skill-declared tools are not included; they attach on ``load_skill``.
    """
    names: list[str] = []
    seen: set[str] = set()

    def _add(name: str) -> None:
        if not name or name in seen:
            return
        seen.add(name)
        names.append(name)

    if skills:
        for name in CORE_SKILL_TOOLS:
            _add(name)
    if knowledge_base_ids:
        for name in KNOWLEDGE_TOOLS:
            _add(name)
    if data_source_ids:
        for name in DATA_SOURCE_TOOLS:
            _add(name)
    if api_connector_ids:
        for name in API_CONNECTOR_TOOLS:
            _add(name)
    for name in platform_capability_tool_names(platform_capabilities):
        _add(name)
    for name in MULTIMEDIA_TOOL_NAMES:
        _add(name)
    return names


@dataclass
class AgentCapabilityProfile(BaseDomainModel):
    """Allowlist of capabilities a custom agent may use."""

    default_tools: list[str] = field(default_factory=list)
    skills: list[str] = field(default_factory=list)
    knowledge_base_ids: list[int] = field(default_factory=list)
    data_source_ids: list[int] = field(default_factory=list)
    api_connector_ids: list[int] = field(default_factory=list)
    platform_capabilities: list[str] = field(default_factory=list)
    model_profile_id: int | None = None
    max_loop_iterations: int | None = None
    memory: AgentMemory | None = None

    @classmethod
    def from_config(cls, config: dict[str, Any] | None) -> AgentCapabilityProfile:
        raw = config or {}
        model_profile_id = raw.get(CONFIG_KEY_MODEL_PROFILE_ID)
        max_loop_raw = raw.get(CONFIG_KEY_MAX_LOOP_ITERATIONS)
        memory = AgentMemory.from_storage(raw)
        return cls(
            default_tools=_default_tools_from_raw(raw),
            skills=_as_str_list(raw.get("skills")),
            knowledge_base_ids=_as_int_list(raw.get("knowledge_base_ids")),
            data_source_ids=_as_int_list(raw.get("data_source_ids")),
            api_connector_ids=_as_int_list(raw.get("api_connector_ids")),
            platform_capabilities=_normalize_platform_capabilities(raw.get("platform_capabilities")),
            model_profile_id=int(model_profile_id) if model_profile_id is not None else None,
            max_loop_iterations=int(max_loop_raw) if max_loop_raw is not None else None,
            memory=memory,
        )

    def to_config(self) -> dict[str, Any]:
        result = {
            "default_tools": list(self.default_tools),
            "skills": list(self.skills),
            "knowledge_base_ids": list(self.knowledge_base_ids),
            "data_source_ids": list(self.data_source_ids),
            "api_connector_ids": list(self.api_connector_ids),
            "platform_capabilities": list(self.platform_capabilities),
        }
        if self.model_profile_id is not None:
            result[CONFIG_KEY_MODEL_PROFILE_ID] = self.model_profile_id
        if self.max_loop_iterations is not None:
            result[CONFIG_KEY_MAX_LOOP_ITERATIONS] = self.max_loop_iterations
        if self.memory is not None:
            nested = self.memory.to_raw()
            if nested:
                result[CONFIG_KEY_MEMORY] = nested
        return result


def chat_media_enabled_for_effective_tools(effective_tool_names: list[str]) -> bool:
    """Workbench upload UI: media tools are on the agent allowlist."""
    return bool(MULTIMEDIA_TOOL_NAMES_FROZEN.intersection(effective_tool_names))


def chat_media_upload_kinds_for_effective_tools(effective_tool_names: list[str]) -> tuple[MediaKind, ...]:
    """Kinds the workbench file picker may offer (one parse tool per kind)."""
    tools = frozenset(effective_tool_names)
    return tuple(kind for kind, tool_name in KIND_PARSE_TOOLS.items() if tool_name in tools)


@dataclass
class CustomAgent(BaseDomainModel):
    """User-created agent with an explicit capability allowlist."""

    id: int
    tenant_id: int
    owner_id: int
    name: str
    description: str | None
    system_prompt: str
    profile: AgentCapabilityProfile
    tags: list[str]
    example_questions: list[str]
    status: str
    created_at: datetime
    updated_at: datetime

    def is_active(self) -> bool:
        return self.status == "active"


def _normalize_platform_capabilities(value: Any) -> list[str]:
    names = _as_str_list(value)
    seen: set[str] = set()
    normalized: list[str] = []
    for name in names:
        if name not in VALID_PLATFORM_CAPABILITIES or name in seen:
            continue
        seen.add(name)
        normalized.append(name)
    return normalized


def _as_str_list(value: Any) -> list[str]:
    if not value:
        return []
    if isinstance(value, list):
        return [str(item).strip() for item in value if str(item).strip()]
    if isinstance(value, str) and value.strip():
        return [value.strip()]
    return []


def _default_tools_from_raw(raw: dict[str, Any]) -> list[str]:
    return _as_str_list(raw.get("default_tools"))


def _as_int_list(value: Any) -> list[int]:
    if not value:
        return []
    ids: list[int] = []
    seen: set[int] = set()
    for item in value if isinstance(value, list) else [value]:
        try:
            parsed = int(item)
        except (TypeError, ValueError):
            continue
        if parsed in seen:
            continue
        seen.add(parsed)
        ids.append(parsed)
    return ids
