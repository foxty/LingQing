"""DTOs for custom agent catalog."""

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator

from apps.tenant_app_service.agent_catalog.domain import VALID_PLATFORM_CAPABILITIES
from apps.tenant_app_service.agents.agent_config import DEFAULT_MAX_LOOP_ITERATIONS

MAX_LOOP_ITERATIONS_UPPER = 200


class InRunSummaryMemoryDTO(BaseModel):
    input_budget_ratio: float | None = Field(
        default=None,
        gt=0.0,
        le=1.0,
        description="In-run summary when prompt estimate exceeds this fraction of model context.",
    )
    soft_token_budget: int | None = Field(
        default=None,
        ge=1,
        description="Optional fixed token gate; overrides input budget ratio when set.",
    )


class AgentMemoryRuntimeDTO(BaseModel):
    in_run_summary: InRunSummaryMemoryDTO | None = None


class AgentMemoryConfigDTO(BaseModel):
    """API contract for ``agents.yaml`` ``memory`` (custom agent persisted config)."""

    runtime: AgentMemoryRuntimeDTO | None = None


class AgentCapabilityConfigDTO(BaseModel):
    default_tools: list[str] = Field(default_factory=list)
    skills: list[str] = Field(default_factory=list)
    knowledge_base_ids: list[int] = Field(default_factory=list)
    data_source_ids: list[int] = Field(default_factory=list)
    api_connector_ids: list[int] = Field(default_factory=list)
    platform_capabilities: list[str] = Field(default_factory=list)
    model_profile_id: int | None = None
    max_loop_iterations: int | None = Field(
        default=None,
        ge=1,
        le=MAX_LOOP_ITERATIONS_UPPER,
        description=(
            f"Max LLM↔tool loop iterations before the run stops; "
            f"omit for platform default ({DEFAULT_MAX_LOOP_ITERATIONS})."
        ),
    )
    memory: AgentMemoryConfigDTO | None = None

    @field_validator("platform_capabilities")
    @classmethod
    def _validate_platform_capabilities(cls, value: list[str]) -> list[str]:
        invalid = [item for item in value if item not in VALID_PLATFORM_CAPABILITIES]
        if invalid:
            supported = ", ".join(sorted(VALID_PLATFORM_CAPABILITIES))
            raise ValueError(f"Invalid platform capabilities: {invalid}. Supported: {supported}")
        seen: set[str] = set()
        normalized: list[str] = []
        for item in value:
            if item in seen:
                continue
            seen.add(item)
            normalized.append(item)
        return normalized


class AgentAttachmentAccessItem(BaseModel):
    resource_type: str
    resource_id: int
    name: str
    can_read: bool


class AgentPlatformDefaultsDTO(BaseModel):
    """Platform code defaults for agent form hints (system agent GET only)."""

    in_run_input_budget_ratio: float = Field(
        description="Default in-run summary input budget ratio when agent omits memory.runtime.in_run_summary.",
    )


class AgentResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    description: str | None = None
    system_prompt: str
    config: AgentCapabilityConfigDTO
    platform_defaults: AgentPlatformDefaultsDTO | None = None
    tags: list[str] = Field(default_factory=list)
    example_questions: list[str] = Field(default_factory=list)
    status: str
    owner_id: int | None = None
    is_system: bool = False
    created_at: datetime | None = None
    updated_at: datetime | None = None
    can_write: bool = False
    can_manage: bool = False
    attachment_access: list[AgentAttachmentAccessItem] = Field(default_factory=list)
    chat_media_enabled: bool = False
    chat_media_upload_kinds: list[str] = Field(default_factory=list)
    chat_media_accept: str = ""


class AgentCreateRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=200)
    description: str | None = None
    system_prompt: str = Field(..., min_length=1)
    config: AgentCapabilityConfigDTO = Field(default_factory=AgentCapabilityConfigDTO)
    tags: list[str] = Field(default_factory=list)
    example_questions: list[str] = Field(default_factory=list)


class AgentUpdateRequest(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    description: str | None = None
    system_prompt: str | None = None
    config: AgentCapabilityConfigDTO | None = None
    tags: list[str] | None = None
    example_questions: list[str] | None = None
    status: str | None = None


class AgentSkillCatalogItem(BaseModel):
    name: str
    description: str = ""
    scope: str
    tools: list[str] = Field(default_factory=list)
