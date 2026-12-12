"""DTOs for tenant module (tenant-app settings, stats, users).

Shared tenant types: ``apps.shared.schemas.tenant`` — e.g.
``from apps.shared.schemas.tenant import TenantDTO, TenantConfigDTO``
"""

import re
from datetime import datetime
from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, Field, field_validator

from apps.shared.schemas.pagination import PaginatedResponse

# Loose RFC-style check; avoids optional `email-validator` for `EmailStr`.
_EMAIL_FORMAT_RE = re.compile(r"^[^\s@]+@[^\s@]+\.[^\s@]+$")


def _validate_tenant_user_password(password: str) -> str:
    """Enforce native password policy for tenant admin user flows."""
    if len(password) < 8:
        raise ValueError("Password must be at least 8 characters long")
    if not re.search(r"[A-Z]", password):
        raise ValueError("Password must contain at least one uppercase letter")
    if not re.search(r"[a-z]", password):
        raise ValueError("Password must contain at least one lowercase letter")
    if not re.search(r"\d", password):
        raise ValueError("Password must contain at least one number")
    return password


TenantUserPassword = Annotated[str, AfterValidator(_validate_tenant_user_password)]


class ModelInfoDTO(BaseModel):
    """Model information from providers.yaml catalog."""

    key: str = Field(..., description="Model key identifier")
    name: str = Field(..., description="Human-readable model name")
    provider: str = Field(..., description="Model provider (bailian, baidu, etc.)")
    description: str | None = Field(None, description="Model description")


class ModelProviderGroupDTO(BaseModel):
    """Provider-grouped model list for settings UI."""

    provider: str = Field(..., description="Logical provider key")
    models: list[ModelInfoDTO] = Field(default_factory=list, description="Models under this provider")


class StatsResponse(BaseModel):
    """Tenant statistics response model."""

    total_documents: int
    total_assets: int
    total_agents: int
    total_storage_bytes: int


class StorageUsageSnapshot(BaseModel):
    """Current storage usage snapshot for a tenant."""

    total_storage_bytes: int
    document_storage_bytes: int
    database_storage_bytes: int | None = None
    vector_storage_bytes: int | None = None
    updated_at: datetime


class TokenUsageSummary(BaseModel):
    """Token usage summary in a period."""

    period_start: datetime
    period_end: datetime
    total_llm_calls: int
    total_llm_errors: int
    total_tool_calls: int
    total_tool_errors: int
    total_input_tokens: int
    total_output_tokens: int
    total_tokens: int
    unique_sessions: int
    unique_threads: int
    unique_users: int
    estimated_cost: float | None = None


class TokenUsageDailyPoint(BaseModel):
    """Daily token usage trend point."""

    date: str
    total_input_tokens: int
    total_output_tokens: int
    total_tokens: int
    llm_calls: int
    llm_errors: int


class TenantUsageSummaryResponse(BaseModel):
    """Combined usage summary response for tenant settings usage tab."""

    storage: StorageUsageSnapshot
    tokens: TokenUsageSummary
    token_daily: list[TokenUsageDailyPoint]


class TokenUsageEventRecord(BaseModel):
    """Single token usage event record."""

    event_id: str
    timestamp: datetime
    session_id: str
    thread_id: str | None = None
    user_id: int | None = None
    username: str | None = None
    agent_id: int | None = None
    agent_name: str | None = None
    model_key: str | None = None
    model_name: str | None = None
    model_label: str | None = None
    input_tokens: int
    output_tokens: int
    total_tokens: int
    cache_read_input_tokens: int | None = Field(
        default=None,
        description="Prompt cache read tokens; subset of input_tokens, not additive",
    )
    reasoning_tokens: int | None = Field(
        default=None,
        description="Extended reasoning/thinking tokens; subset of output_tokens for most providers",
    )
    duration_ms: float | None = None
    status: str


class TokenUsageEventsResponse(BaseModel):
    """Paginated token usage event response."""

    page: int
    page_size: int
    total: int
    total_pages: int
    rows: list[TokenUsageEventRecord]


class TenantUserDTO(BaseModel):
    """Tenant user response model."""

    id: int
    username: str
    role: Literal["admin", "member", "viewer"]
    tenant_id: int
    tenant_name: str
    membership_status: str
    is_break_glass: bool = False


class TenantUserListResponse(PaginatedResponse[TenantUserDTO]):
    """Paginated tenant user list for admin settings (extends shared envelope)."""

    total_tenant_members: int = Field(
        ...,
        ge=0,
        description="All memberships in tenant (ignores search)",
    )
    active_admin_count: int = Field(
        ...,
        ge=0,
        description="Active admins in tenant (for role/deactivate invariants)",
    )


class TenantUserCreateRequest(BaseModel):
    """Create tenant user request."""

    username: str = Field(..., min_length=1, description="Login username")
    password: TenantUserPassword = Field(
        ...,
        description="Password (min 8 chars, uppercase, lowercase, number)",
    )
    role: Literal["admin", "member", "viewer"]
    email: str | None = None

    @field_validator("email", mode="before")
    @classmethod
    def _normalize_optional_email(cls, value: object) -> str | None:
        """Accept omit/empty as None; validate non-empty strings without extra deps."""
        if value is None:
            return None
        if not isinstance(value, str):
            raise TypeError("email must be a string or null")
        candidate = value.strip()
        if not candidate:
            return None
        if not _EMAIL_FORMAT_RE.match(candidate):
            raise ValueError("Enter a valid email address")
        return candidate.lower()


class TenantUserResetPasswordRequest(BaseModel):
    """Reset tenant user password request."""

    new_password: TenantUserPassword


class TenantUserUpdateRequest(BaseModel):
    """Update tenant user request."""

    role: Literal["admin", "member", "viewer"]


class TenantEgressSettingsDTO(BaseModel):
    """Tenant allowlist for internal API connector egress."""

    internal_connectors_enabled: bool = False
    allowed_destination_domains: list[str] = Field(default_factory=list)


class UpdateTenantEgressSettingsRequest(BaseModel):
    internal_connectors_enabled: bool | None = None
    allowed_destination_domains: list[str] | None = None
