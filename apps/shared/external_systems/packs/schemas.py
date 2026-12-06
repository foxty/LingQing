"""Schemas for repository-shipped API connector packs."""

from __future__ import annotations

from typing import Any, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

from apps.shared.external_systems.api_connector.constants import (
    AUTH_TYPE_API_KEY,
    AUTH_TYPE_BASIC,
    AUTH_TYPE_BEARER,
    AUTH_TYPE_NONE,
    AUTH_TYPE_OAUTH2,
    TOKEN_AUTH_METHOD_CLIENT_SECRET_POST,
)
from apps.shared.external_systems.api_connector.domain import AuthType, TokenAuthMethod
from apps.shared.external_systems.api_connector.schemas import ApiExecutionRulesSchema
from apps.shared.external_systems.domain.types import CREDENTIAL_MODE_USER, CredentialModeStr


class PackConnectorSchema(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str
    description: str | None = None
    base_url: str
    base_url_overridable: bool = False
    credential_mode: CredentialModeStr = CREDENTIAL_MODE_USER
    auth_type: AuthType = AUTH_TYPE_OAUTH2


class PackOAuthAuthorizeBehaviorSchema(BaseModel):
    """Non-RFC authorize URL behavior declared by the integration pack (vendor-specific data)."""

    model_config = ConfigDict(extra="forbid")

    pkce_exempt_hosts: list[str] = Field(default_factory=list)
    pkce_exempt_path: str = "/oauth"


class PackOAuthTokenBehaviorSchema(BaseModel):
    """Non-RFC token exchange behavior declared by the integration pack."""

    model_config = ConfigDict(extra="forbid")

    minimal_body_hosts: list[str] = Field(default_factory=list)
    minimal_body_path: str | None = None


class PackOAuthSchema(BaseModel):
    model_config = ConfigDict(extra="forbid")

    authorize_url: str
    token_url: str
    scopes: list[str] = Field(default_factory=list)
    scope_param: str = "scope"
    token_auth_method: TokenAuthMethod = TOKEN_AUTH_METHOD_CLIENT_SECRET_POST
    token_response_path: str | None = None
    extra_authorize_params: dict[str, str] = Field(default_factory=dict)
    authorize: PackOAuthAuthorizeBehaviorSchema | None = None
    token: PackOAuthTokenBehaviorSchema | None = None

    def protocol_auth_config_fields(self) -> dict[str, Any]:
        """OAuth protocol variant fields stored on connector ``auth_config`` (from pack, not infra)."""
        fields: dict[str, Any] = {}
        if self.authorize is not None:
            fields["pkce_exempt_hosts"] = list(self.authorize.pkce_exempt_hosts)
            fields["pkce_exempt_path"] = self.authorize.pkce_exempt_path
        if self.token is not None:
            fields["token_minimal_body_hosts"] = list(self.token.minimal_body_hosts)
            if self.token.minimal_body_path is not None:
                fields["token_minimal_body_path"] = self.token.minimal_body_path
        return fields


class PackApiKeyAuthSchema(BaseModel):
    model_config = ConfigDict(extra="forbid")

    key_name: str = "X-API-Key"


class PackBearerAuthSchema(BaseModel):
    """Bearer packs rely on install-time token; manifest block is optional metadata."""

    model_config = ConfigDict(extra="forbid")


class PackBasicAuthSchema(BaseModel):
    """HTTP Basic packs rely on install-time username/password."""

    model_config = ConfigDict(extra="forbid")


class PackOperationSchema(BaseModel):
    model_config = ConfigDict(extra="forbid")

    method: str
    path: str
    operation_id: str
    summary: str
    description: str | None = None
    request_schema: dict[str, Any]
    response_schema: dict[str, Any]
    enabled: bool = True


class ApiConnectorPackManifest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    pack_id: str = Field(..., pattern=r"^[a-z0-9][a-z0-9-]*$")
    version: str = Field(..., pattern=r"^\d+\.\d+\.\d+$")
    icon: str | None = Field(
        default=None,
        pattern=r"^[a-z0-9][a-z0-9-]*$",
        description="Optional portal Lucide map override; else pack_id or pack_id minus -user suffix",
    )
    agent_instructions: str | None = Field(default=None, max_length=8000)
    connector: PackConnectorSchema
    oauth: PackOAuthSchema | None = None
    api_key: PackApiKeyAuthSchema | None = None
    bearer: PackBearerAuthSchema | None = None
    basic: PackBasicAuthSchema | None = None
    execution_rules: ApiExecutionRulesSchema = Field(default_factory=ApiExecutionRulesSchema)
    operations: list[PackOperationSchema] = Field(..., min_length=1)

    @model_validator(mode="after")
    def _coerce_auth_sections(self) -> Self:
        auth = self.connector.auth_type
        if auth == AUTH_TYPE_OAUTH2:
            if self.oauth is None:
                raise ValueError("oauth is required when connector.auth_type is oauth2")
        elif auth == AUTH_TYPE_API_KEY:
            if self.api_key is None:
                self.api_key = PackApiKeyAuthSchema()
            if self.oauth is not None:
                raise ValueError("oauth must be omitted for non-oauth2 packs")
        elif auth == AUTH_TYPE_BEARER:
            if self.bearer is None:
                self.bearer = PackBearerAuthSchema()
            if self.oauth is not None:
                raise ValueError("oauth must be omitted for non-oauth2 packs")
        elif auth == AUTH_TYPE_BASIC:
            if self.basic is None:
                self.basic = PackBasicAuthSchema()
            if self.oauth is not None:
                raise ValueError("oauth must be omitted for non-oauth2 packs")
        elif auth == AUTH_TYPE_NONE:
            if self.oauth is not None:
                raise ValueError("oauth must be omitted for non-oauth2 packs")
        else:
            raise ValueError(f"Unsupported connector.auth_type in pack: {auth}")
        return self

    @property
    def pack_ref(self) -> str:
        """Major compatibility identity stored on connectors (not full semver)."""
        major = self.version.split(".", maxsplit=1)[0]
        return f"{self.pack_id}@{major}"

    @property
    def icon_key(self) -> str:
        """Portal Lucide map key (``packProviderIcon.tsx``)."""
        if self.icon and self.icon.strip():
            return self.icon.strip()
        if self.pack_id.endswith("-user"):
            return self.pack_id[: -len("-user")]
        return self.pack_id


class ApiConnectorPackSummary(BaseModel):
    pack_id: str
    version: str
    name: str
    description: str | None = None
    auth_type: AuthType
    credential_mode: CredentialModeStr
    base_url_overridable: bool = False
    icon_key: str


class ApiConnectorPackListResponse(BaseModel):
    items: list[ApiConnectorPackSummary]
