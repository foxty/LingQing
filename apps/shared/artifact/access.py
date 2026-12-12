"""Artifact access control helpers.

Reusable across routers for ownership/sharing and RBAC manage bypass checks.
Bypass order: tenant.admin, then per-type *_MANAGE from `RESOURCE_SHARE_CONFIG` (same
map as the share control plane). Owner + ACL grants always apply for non-bypass access.
Authorization policy lives here; ArtifactRepository only loads data (e.g. shares).
"""

from typing import Literal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from apps.shared.authz.acl import AclCheckInput, AclDecision, evaluate_acl_action
from apps.shared.authz.acl_share_config import actor_has_resource_manage_bypass
from apps.shared.common.exceptions import AuthorizationError, ResourceNotFoundError
from apps.shared.infra.db.models import Artifact


async def _require_artifact_access(
    *,
    db: AsyncSession,
    tenant_id: int,
    user_id: int,
    user_role: str,
    artifact_type: str,
    resource_id: int,
    operation: Literal["read", "write"] = "read",
) -> Artifact:
    """Resolve artifact by resource and enforce access."""
    stmt = select(Artifact).where(
        Artifact.tenant_id == tenant_id,
        Artifact.artifact_type == artifact_type,
        Artifact.resource_id == resource_id,
    )
    result = await db.execute(stmt)
    artifact = result.scalar_one_or_none()
    if not artifact:
        raise ResourceNotFoundError(f"{artifact_type} {resource_id} not found")

    has_manage = await actor_has_resource_manage_bypass(
        db,
        tenant_id=tenant_id,
        user_role=user_role,
        resource_type=artifact_type,
    )

    effective_owner_id = artifact.owner_id

    acl_decision = await evaluate_acl_action(
        db=db,
        acl_input=AclCheckInput(
            tenant_id=tenant_id,
            user_id=user_id,
            user_role=user_role,
            resource_type=artifact_type,
            resource_id=resource_id,
            action=operation,
            resource_owner_id=effective_owner_id,
            has_manage_permission=has_manage,
        ),
    )
    if acl_decision == AclDecision.ALLOW:
        return artifact
    if acl_decision == AclDecision.DENY:
        raise AuthorizationError("Access denied")

    # ACL is not configured for this resource. Owner or RBAC manage bypass can still access.
    owner_id = effective_owner_id
    if has_manage or owner_id == user_id:
        return artifact
    raise AuthorizationError("Access denied")


async def require_artifact_record_read(
    *,
    db: AsyncSession,
    tenant_id: int,
    user_id: int,
    user_role: str,
    artifact_id: int,
) -> Artifact:
    """Load an artifact row by record id and enforce read access on its underlying resource."""
    stmt = select(Artifact).where(Artifact.id == artifact_id, Artifact.tenant_id == tenant_id)
    result = await db.execute(stmt)
    record = result.scalar_one_or_none()
    if record is None:
        raise ResourceNotFoundError(f"Artifact {artifact_id} not found")

    guard = ArtifactAccessGuard(
        db=db,
        tenant_id=tenant_id,
        user_id=user_id,
        user_role=user_role,
        artifact_type=record.artifact_type,
    )
    await guard.require_read(resource_id=record.resource_id)
    return record


class ArtifactAccessGuard:
    """Reusable guard for artifact read/write/owner-manage checks."""

    def __init__(
        self,
        *,
        db: AsyncSession,
        tenant_id: int,
        user_id: int,
        user_role: str,
        artifact_type: str,
    ):
        self._db = db
        self._tenant_id = tenant_id
        self._user_id = user_id
        self._user_role = user_role
        self._artifact_type = artifact_type
        self._has_manage: bool | None = None

    async def _get_has_manage(self) -> bool:
        if self._has_manage is None:
            self._has_manage = await actor_has_resource_manage_bypass(
                self._db,
                tenant_id=self._tenant_id,
                user_role=self._user_role,
                resource_type=self._artifact_type,
            )
        return self._has_manage

    async def _require(self, *, resource_id: int, operation: Literal["read", "write"]) -> Artifact:
        return await _require_artifact_access(
            db=self._db,
            tenant_id=self._tenant_id,
            user_id=self._user_id,
            user_role=self._user_role,
            artifact_type=self._artifact_type,
            resource_id=resource_id,
            operation=operation,
        )

    async def require_read(self, *, resource_id: int) -> Artifact:
        return await self._require(resource_id=resource_id, operation="read")

    async def require_write(self, *, resource_id: int) -> Artifact:
        return await self._require(resource_id=resource_id, operation="write")

    async def require_owner_or_manage(self, *, resource_id: int, allow_shared_write: bool) -> Artifact:
        artifact = await self.require_read(resource_id=resource_id)
        owner_id = artifact.owner_id
        if owner_id == self._user_id:
            return artifact
        has_manage = await self._get_has_manage()
        if has_manage:
            return artifact
        if allow_shared_write:
            await self.require_write(resource_id=resource_id)
            return artifact
        raise AuthorizationError("Access denied")
