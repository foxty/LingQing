"""Pydantic schemas for API connector APIs."""

from __future__ import annotations

from datetime import datetime
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Discriminator, Field, Tag

from apps.shared.external_systems.api_connector.constants import (
    AUTH_REQUIREMENT_REQUIRED,
    AUTH_TYPE_NONE,
    AUTH_TYPE_OAUTH2,
    DEFAULT_HTTP_TIMEOUT_MS,
    DEFAULT_MAX_CONCURRENT_REQUESTS,
    DEFAULT_MAX_REQUESTS_PER_SECOND,
    DEFAULT_MAX_RETRIES,
    DEFAULT_RETRY_BACKOFF_MS,
    DEFAULT_RETRY_ON_STATUS,
    REQUEST_ENCODING_JSON,
    RISK_LEVEL_MEDIUM,
    TOKEN_AUTH_METHOD_CLIENT_SECRET_POST,
)
from apps.shared.external_systems.api_connector.domain import (
    AuthRequirement,
    AuthType,
    ConnectorStatus,
    ExecutionRulesDomain,
    OperationSource,
    OperationStatus,
    RatePolicyDomain,
    RequestEncoding,
    RiskLevel,
    SchemaSourceType,
    TokenAuthMethod,
)
from apps.shared.external_systems.domain.types import (
    CREDENTIAL_MODE_SHARED,
    CredentialModeStr,
    UserConnectionStatus,
)
from apps.shared.external_systems.oauth.dtos import IntegrationOAuthStartResponse
from apps.shared.schemas.masked_fields import MaskedFieldsMixin
from apps.shared.schemas.pagination import PaginatedResponse

# Pydantic validation models for API boundary
# These validate incoming requests and convert to domain dataclasses


def _get_auth_method(v: Any) -> str:
    """Extract discriminator field from auth config dict."""
    if isinstance(v, dict):
        return v.get("auth_method", "none")
    return "none"


class ApiKeyAuthConfigSchema(BaseModel):
    """API Key authentication configuration (Pydantic validation)."""

    model_config = ConfigDict(extra="forbid")
    auth_method: Literal["api_key"] = Field(default="api_key")
    key_name: str = Field(default="X-API-Key")
    key_value: str | None = None
    api_key: str | None = None


class BearerAuthConfigSchema(BaseModel):
    """Bearer token authentication configuration (Pydantic validation)."""

    model_config = ConfigDict(extra="forbid")
    auth_method: Literal["bearer"] = Field(default="bearer")
    token: str | None = None
    access_token: str | None = None


class BasicAuthConfigSchema(BaseModel):
    """HTTP Basic authentication configuration (Pydantic validation)."""

    model_config = ConfigDict(extra="forbid")
    auth_method: Literal["basic"] = Field(default="basic")
    username: str | None = None
    password: str | None = None


class NoAuthConfigSchema(BaseModel):
    """No authentication configuration (Pydantic validation)."""

    model_config = ConfigDict(extra="forbid")
    auth_method: Literal["none"] = Field(default="none")


class CustomAuthConfigSchema(BaseModel):
    """Custom/session-based authentication configuration (Pydantic validation)."""

    model_config = ConfigDict(extra="forbid")
    auth_method: Literal["custom"] = Field(default="custom")
    login_endpoint: str = Field(..., description="Path to login endpoint")
    login_method: str = Field(default="POST")
    login_payload_template: dict[str, Any] = Field(default_factory=dict)
    token_extraction: dict[str, str] = Field(default_factory=dict)
    request_headers: dict[str, str] = Field(default_factory=dict)
    extra_config: dict[str, Any] = Field(default_factory=dict)


class OAuth2AuthConfigSchema(BaseModel):
    """OAuth 2.0 application configuration; user tokens are stored separately."""

    model_config = ConfigDict(extra="forbid")
    auth_method: Literal[AUTH_TYPE_OAUTH2] = Field(default=AUTH_TYPE_OAUTH2)
    authorize_url: str
    token_url: str
    client_id: str
    client_secret: str | None = None
    scopes: list[str] = Field(default_factory=list)
    scope_param: str = Field(default="scope", min_length=1, max_length=64)
    redirect_uri: str | None = None
    token_auth_method: TokenAuthMethod = TOKEN_AUTH_METHOD_CLIENT_SECRET_POST
    token_response_path: str | None = Field(default=None, max_length=255)
    extra_authorize_params: dict[str, str] = Field(default_factory=dict)
    pkce_exempt_hosts: list[str] = Field(default_factory=list)
    pkce_exempt_path: str | None = None
    token_minimal_body_hosts: list[str] = Field(default_factory=list)
    token_minimal_body_path: str | None = None


# Discriminated union for API validation
AuthConfigSchema = Annotated[
    (
        Annotated[NoAuthConfigSchema, Tag("none")]
        | Annotated[ApiKeyAuthConfigSchema, Tag("api_key")]
        | Annotated[BearerAuthConfigSchema, Tag("bearer")]
        | Annotated[BasicAuthConfigSchema, Tag("basic")]
        | Annotated[CustomAuthConfigSchema, Tag("custom")]
        | Annotated[OAuth2AuthConfigSchema, Tag(AUTH_TYPE_OAUTH2)]
    ),
    Discriminator(_get_auth_method),
]


class ApiRatePolicySchema(BaseModel):
    timeout_ms: int = DEFAULT_HTTP_TIMEOUT_MS
    max_retries: int = DEFAULT_MAX_RETRIES
    retry_backoff_ms: int = DEFAULT_RETRY_BACKOFF_MS
    retry_on_status: list[int] = Field(default_factory=lambda: list(DEFAULT_RETRY_ON_STATUS))
    max_requests_per_second: float = DEFAULT_MAX_REQUESTS_PER_SECOND
    burst_size: int | None = None
    max_concurrent_requests: int = DEFAULT_MAX_CONCURRENT_REQUESTS

    def to_domain(self) -> RatePolicyDomain:
        return RatePolicyDomain.from_raw(self.model_dump(exclude_none=True))

    @classmethod
    def from_domain(cls, domain: RatePolicyDomain) -> ApiRatePolicySchema:
        return cls(**domain.to_policy_dict())


class ApiExecutionRulesSchema(BaseModel):
    model_config = ConfigDict(extra="forbid")

    default_request_encoding: RequestEncoding = REQUEST_ENCODING_JSON
    success_json_path: str | None = Field(default=None, max_length=255)
    success_value: Any = True
    error_json_path: str | None = Field(default=None, max_length=255)

    def to_domain(self) -> ExecutionRulesDomain:
        return ExecutionRulesDomain.from_raw(self.model_dump())


# API request/response schemas
class ApiConnectorCreateRequest(BaseModel):
    name: str
    description: str | None = None
    base_url: str
    allow_internal_traffic: bool = False
    credential_mode: CredentialModeStr = CREDENTIAL_MODE_SHARED
    auth_type: AuthType = AUTH_TYPE_NONE
    # Use discriminated union with 'auth_method' field for proper validation and serialization
    auth_config: AuthConfigSchema = Field(default_factory=dict)
    rate_policy: ApiRatePolicySchema = Field(default_factory=ApiRatePolicySchema)
    execution_rules: ApiExecutionRulesSchema = Field(default_factory=ApiExecutionRulesSchema)
    schema_source_type: SchemaSourceType
    schema_source_url: str | None = None


class ApiConnectorUpdateRequest(BaseModel):
    name: str | None = None
    description: str | None = None
    base_url: str | None = None
    allow_internal_traffic: bool | None = None
    credential_mode: CredentialModeStr | None = None
    auth_type: AuthType | None = None
    # Use discriminated union with 'auth_method' field for proper validation and serialization
    auth_config: AuthConfigSchema | None = None
    rate_policy: ApiRatePolicySchema | None = None
    execution_rules: ApiExecutionRulesSchema | None = None
    schema_source_type: SchemaSourceType | None = None
    schema_source_url: str | None = None
    status: ConnectorStatus | None = None
    agent_instructions: str | None = Field(default=None, max_length=8000)


class ApiConnectorResponse(MaskedFieldsMixin):
    id: int
    tenant_id: int
    owner_id: int
    owner_name: str | None = Field(default=None, description="Canonical owner username")
    name: str
    description: str | None
    base_url: str
    allow_internal_traffic: bool = False
    auth_type: AuthType
    auth_config: dict[str, Any]
    rate_policy: ApiRatePolicySchema
    execution_rules: ApiExecutionRulesSchema = Field(default_factory=ApiExecutionRulesSchema)
    pack_ref: str | None = None
    installed_pack_version: str | None = None
    pack_catalog_version: str | None = None
    pack_update_available: bool = False
    agent_instructions: str | None = None
    schema_source_type: SchemaSourceType
    schema_source_url: str | None
    schema_metadata: dict[str, Any]
    schema_last_synced_at: datetime | None
    status: ConnectorStatus
    credential_mode: CredentialModeStr = CREDENTIAL_MODE_SHARED
    user_connection_status: UserConnectionStatus | None = None
    can_write: bool = Field(
        default=False,
        description="Whether the current actor may update this connector (ABAC + owner/admin policy).",
    )
    created_at: datetime
    updated_at: datetime


class ApiConnectorListResponse(PaginatedResponse[ApiConnectorResponse]):
    """Paginated API connector list response."""


class SyncSchemaRequest(BaseModel):
    file_content: str | None = None


# Stable OpenAPI component name (same shape as integration kernel DTO).
ApiConnectorOAuthStartResponse = IntegrationOAuthStartResponse


class SyncSchemaSummaryDTO(BaseModel):
    added: int
    updated: int
    staled: int
    unchanged: int


class InstallPackAuthInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    client_id: str | None = None
    client_secret: str | None = None
    redirect_uri: str | None = None
    api_key: str | None = None
    token: str | None = None
    username: str | None = None
    password: str | None = None
    base_url: str | None = None
    connector_name: str | None = None


class PackSyncSummaryDTO(BaseModel):
    added: int
    updated: int
    staled: int
    unchanged: int
    installed_pack_version: str
    catalog_version: str
    scopes_changed: bool = False
    scopes_expanded: bool = False
    oauth_endpoints_changed: bool = False


class SyncSchemaResponse(BaseModel):
    operations_created: int
    added: int
    updated: int
    staled: int
    unchanged: int


class ApiOperationCreateRequest(BaseModel):
    method: str
    path_template: str
    operation_id: str | None = None
    summary: str = ""
    description: str | None = None
    tags: list[str] = Field(default_factory=list)
    request_schema: dict[str, Any]
    response_schema: dict[str, Any]
    auth_requirement: AuthRequirement = AUTH_REQUIREMENT_REQUIRED
    risk_level: RiskLevel = RISK_LEVEL_MEDIUM


class ApiOperationUpdateRequest(BaseModel):
    method: str | None = None
    path_template: str | None = None
    operation_id: str | None = None
    summary: str | None = None
    description: str | None = None
    tags: list[str] | None = None
    request_schema: dict[str, Any] | None = None
    response_schema: dict[str, Any] | None = None
    auth_requirement: AuthRequirement | None = None
    risk_level: RiskLevel | None = None


class ApiOperationResponse(BaseModel):
    id: int
    connector_id: int
    operation_uid: str
    method: str
    path_template: str
    operation_id: str | None
    summary: str
    description: str | None
    tags: list[str]
    request_schema: dict[str, Any] | None
    response_schema: dict[str, Any] | None
    auth_requirement: AuthRequirement
    risk_level: RiskLevel
    source: OperationSource
    upstream_key: str | None
    status: OperationStatus
    owner_id: int
    created_at: datetime
    updated_at: datetime
    last_vector_synced_at: datetime | None = None
    last_vector_sync_error: str | None = None
    last_vector_sync_failed_at: datetime | None = None


class ApiOperationStatusUpdateRequest(BaseModel):
    status: OperationStatus


class ApiOperationSearchResponse(PaginatedResponse[ApiOperationResponse]):
    pass


class ApiOperationStatsResponse(BaseModel):
    path_count: int
    total: int
    active: int
    disabled: int
    stale: int
    manual: int
    imported: int


class ApiOperationCallParameters(BaseModel):
    """Typed payload for external API operation runtime arguments.

    Keys:
    - path: path template variables, e.g. {"user_id": 1}
    - query: URL query parameters
    - header: additional request headers
    - body: JSON request body
    """

    path: dict[str, Any] = Field(default_factory=dict)
    query: dict[str, Any] = Field(default_factory=dict)
    header: dict[str, Any] = Field(default_factory=dict)
    body: Any = None


class ApiOperationCallRequest(BaseModel):
    parameters: ApiOperationCallParameters = Field(default_factory=ApiOperationCallParameters)


class ApiOperationCallResponse(BaseModel):
    status_code: int
    body: Any
    headers: dict[str, str]
    elapsed_ms: float
    error: str | None = None
