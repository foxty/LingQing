"""API contracts for ACL share management (control plane)."""

from typing import Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

from apps.shared.common.domain.types import (
    ACL_PERMISSION_READ,
    ACL_PRINCIPAL_USER,
    AclSharePermission,
    AclSharePrincipalType,
    AclShareResourceType,
)


class AclShareRequest(BaseModel):
    """Request payload for creating/updating one share grant (user or entire tenant)."""

    principal_type: AclSharePrincipalType = Field(
        default=ACL_PRINCIPAL_USER,
        description="Share target: user or tenant (all members)",
    )
    user_id: int | None = Field(default=None, description="User ID when principal_type is user")
    permission: AclSharePermission = Field(
        default=ACL_PERMISSION_READ,
        description="Permission level: read or write",
    )

    @model_validator(mode="after")
    def validate_principal(self) -> Self:
        if self.principal_type == ACL_PRINCIPAL_USER:
            if self.user_id is None:
                raise ValueError("user_id is required when principal_type is user")
            return self
        if self.user_id is not None:
            raise ValueError("user_id must be omitted when principal_type is tenant")
        return self


class AclShareResponse(BaseModel):
    """ACL share row serialized for UI consumption."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    resource_type: AclShareResourceType
    resource_id: int
    principal_type: AclSharePrincipalType = ACL_PRINCIPAL_USER
    shared_with_user_id: int | None = None
    shared_with_username: str | None = None
    permission: str
    shared_by: int | None = None
    created_at: str


class AclShareListResponse(BaseModel):
    """GET /shares response: share rows plus caller's manage capability flag."""

    shares: list[AclShareResponse]
    can_manage: bool
    owner_user_id: int | None = None
    owner_username: str | None = None


class AclShareCandidateResponse(BaseModel):
    """Candidate user item for ACL share autocomplete."""

    id: int
    username: str
