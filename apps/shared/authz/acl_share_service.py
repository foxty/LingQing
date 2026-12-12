"""ACL share management (control plane)."""

from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from apps.shared.audit_event.record_helpers import record_acl_share_create, record_acl_share_revoke
from apps.shared.authz.acl_grant_repository import AclGrantRepository
from apps.shared.authz.acl_share_config import RESOURCE_SHARE_CONFIG, ResourceShareConfig, get_resource_share_config
from apps.shared.authz.acl_share_dtos import (
    AclShareCandidateResponse,
    AclShareListResponse,
    AclShareRequest,
    AclShareResponse,
)
from apps.shared.authz.ta_rbac import role_has_permission
from apps.shared.common.domain.actor import ActorContext
from apps.shared.common.domain.types import (
    ACL_PERMISSION_MANAGE,
    ACL_PERMISSION_READ,
    ACL_PERMISSION_WRITE,
    ACL_PRINCIPAL_TENANT,
    ACL_PRINCIPAL_USER,
    RESOURCE_ACL_STATUS_ACTIVE,
    AclShareResourceType,
    acl_tenant_principal_id,
)
from apps.shared.common.exceptions import AuthorizationError, ResourceNotFoundError, ValidationError
from apps.shared.infra.db.models import ResourceAcl

_PERMISSION_PRIORITY: dict[str, int] = {
    ACL_PERMISSION_READ: 1,
    ACL_PERMISSION_WRITE: 2,
    ACL_PERMISSION_MANAGE: 3,
}


class AclShareService:
    def __init__(self, db: AsyncSession) -> None:
        self._db = db
        self._grants = AclGrantRepository(db)

    @classmethod
    def create(cls, db: AsyncSession) -> AclShareService:
        return cls(db)

    @staticmethod
    def _normalize_display_permission(permission: str) -> str:
        return ACL_PERMISSION_WRITE if permission == ACL_PERMISSION_MANAGE else permission

    def _require_config(self, resource_type: AclShareResourceType) -> ResourceShareConfig:
        config = get_resource_share_config(resource_type)
        if not config:
            allowed = ", ".join(sorted(RESOURCE_SHARE_CONFIG.keys()))
            raise ValidationError(f"Unsupported resource_type: {resource_type}. Allowed: {allowed}")
        return config

    async def _load_resource_and_owner(
        self,
        *,
        tenant_id: int,
        resource_type: AclShareResourceType,
        resource_id: int,
    ) -> tuple[Any, int | None, ResourceShareConfig]:
        config = self._require_config(resource_type)
        model = config.model
        stmt = select(model).where(model.tenant_id == tenant_id, model.id == resource_id)
        resource = (await self._db.execute(stmt)).scalar_one_or_none()
        if resource is None:
            raise ResourceNotFoundError(f"{resource_type} {resource_id} not found")
        owner_id = getattr(resource, "owner_id", None)
        return resource, owner_id, config

    async def require_owner_or_manage(
        self,
        *,
        actor: ActorContext,
        resource_type: AclShareResourceType,
        resource_id: int,
    ) -> tuple[Any, int | None]:
        resource, owner_id, config = await self._load_resource_and_owner(
            tenant_id=actor.tenant_id,
            resource_type=resource_type,
            resource_id=resource_id,
        )
        if owner_id == actor.user_id:
            return resource, owner_id
        has_manage = await role_has_permission(
            db=self._db,
            tenant_id=actor.tenant_id,
            role_key=actor.user_role,
            permission=config.manage_permission,
        )
        if has_manage:
            return resource, owner_id
        raise AuthorizationError("Only the owner or manager can manage shares")

    async def actor_can_manage_shares(
        self,
        *,
        actor: ActorContext,
        resource_type: AclShareResourceType,
        resource_id: int,
    ) -> bool:
        _resource, owner_id, config = await self._load_resource_and_owner(
            tenant_id=actor.tenant_id,
            resource_type=resource_type,
            resource_id=resource_id,
        )
        if owner_id == actor.user_id:
            return True
        return await role_has_permission(
            db=self._db,
            tenant_id=actor.tenant_id,
            role_key=actor.user_role,
            permission=config.manage_permission,
        )

    async def require_can_view_shares(
        self,
        *,
        actor: ActorContext,
        resource_type: AclShareResourceType,
        resource_id: int,
    ) -> None:
        if await self.actor_can_manage_shares(
            actor=actor,
            resource_type=resource_type,
            resource_id=resource_id,
        ):
            return

        acl_stmt = select(ResourceAcl.id).where(
            ResourceAcl.tenant_id == actor.tenant_id,
            ResourceAcl.resource_type == resource_type,
            ResourceAcl.resource_id == resource_id,
            ResourceAcl.status == RESOURCE_ACL_STATUS_ACTIVE,
        )
        resource_acl_id = (await self._db.execute(acl_stmt)).scalar_one_or_none()
        if resource_acl_id is not None:
            has_grant = await self._grants.actor_has_allow_grant(
                tenant_id=actor.tenant_id,
                user_id=actor.user_id,
                user_role=actor.user_role,
                resource_type=resource_type,
                resource_id=resource_id,
            )
            if has_grant:
                return
        raise AuthorizationError("Only the owner or a user with access can view shares")

    async def share(
        self,
        *,
        actor: ActorContext,
        resource_type: AclShareResourceType,
        resource_id: int,
        request: AclShareRequest,
    ) -> AclShareResponse:
        if request.principal_type == ACL_PRINCIPAL_USER and request.user_id == actor.user_id:
            raise AuthorizationError("Cannot share with yourself")

        _resource, owner_id = await self.require_owner_or_manage(
            actor=actor,
            resource_type=resource_type,
            resource_id=resource_id,
        )
        await self._grants.ensure_resource_acl(
            tenant_id=actor.tenant_id,
            resource_type=resource_type,
            resource_id=resource_id,
            owner_id=owner_id,
        )

        shared_with_username: str | None = None
        principal_type = request.principal_type
        principal_id: str
        audit_user_id: int | None = None

        if principal_type == ACL_PRINCIPAL_USER:
            assert request.user_id is not None
            shared_user = await self._grants.get_user_in_tenant(
                tenant_id=actor.tenant_id,
                user_id=request.user_id,
            )
            if shared_user is None:
                raise ResourceNotFoundError("User not found in this tenant")
            shared_with_username = shared_user[1]
            principal_id = str(request.user_id)
            audit_user_id = request.user_id
        else:
            principal_id = acl_tenant_principal_id(actor.tenant_id)

        await self._grants.delete_grants_for_principal(
            tenant_id=actor.tenant_id,
            resource_type=resource_type,
            resource_id=resource_id,
            principal_type=principal_type,
            principal_id=principal_id,
        )
        grant = await self._grants.add_allow_grant(
            tenant_id=actor.tenant_id,
            resource_type=resource_type,
            resource_id=resource_id,
            principal_type=principal_type,
            principal_id=principal_id,
            permission=request.permission,
            created_by=actor.user_id,
        )
        await record_acl_share_create(
            self._db,
            tenant_id=actor.tenant_id,
            actor_user_id=actor.user_id,
            resource_type=resource_type,
            resource_id=resource_id,
            principal_type=principal_type,
            shared_with_user_id=audit_user_id,
            permission=request.permission,
        )

        return AclShareResponse(
            id=grant.id,
            resource_type=resource_type,
            resource_id=resource_id,
            principal_type=principal_type,
            shared_with_user_id=audit_user_id,
            shared_with_username=shared_with_username,
            permission=request.permission,
            shared_by=grant.created_by,
            created_at=grant.created_at.isoformat(),
        )

    async def list_shares(
        self,
        *,
        actor: ActorContext,
        resource_type: AclShareResourceType,
        resource_id: int,
    ) -> AclShareListResponse:
        await self.require_can_view_shares(
            actor=actor,
            resource_type=resource_type,
            resource_id=resource_id,
        )
        can_manage = await self.actor_can_manage_shares(
            actor=actor,
            resource_type=resource_type,
            resource_id=resource_id,
        )
        _resource, owner_id, _ = await self._load_resource_and_owner(
            tenant_id=actor.tenant_id,
            resource_type=resource_type,
            resource_id=resource_id,
        )
        owner_username: str | None = None
        if owner_id is not None:
            owners = await self._grants.get_usernames_by_user_ids(
                tenant_id=actor.tenant_id,
                user_ids=[owner_id],
            )
            owner_username = owners.get(owner_id)

        grant_rows = await self._grants.list_share_allow_grants(
            tenant_id=actor.tenant_id,
            resource_type=resource_type,
            resource_id=resource_id,
        )
        if not grant_rows:
            return AclShareListResponse(
                shares=[],
                can_manage=can_manage,
                owner_user_id=owner_id,
                owner_username=owner_username,
            )

        best_grant_by_user: dict[int, Any] = {}
        best_tenant_grant: Any | None = None
        for grant in grant_rows:
            if grant.principal_type == ACL_PRINCIPAL_TENANT:
                if best_tenant_grant is None or _PERMISSION_PRIORITY.get(
                    grant.permission, 0
                ) > _PERMISSION_PRIORITY.get(best_tenant_grant.permission, 0):
                    best_tenant_grant = grant
                continue
            if not str(grant.principal_id).isdigit():
                continue
            user_id = int(grant.principal_id)
            existing = best_grant_by_user.get(user_id)
            if existing is None or _PERMISSION_PRIORITY.get(grant.permission, 0) > _PERMISSION_PRIORITY.get(
                existing.permission, 0
            ):
                best_grant_by_user[user_id] = grant

        username_map = await self._grants.get_usernames_by_user_ids(
            tenant_id=actor.tenant_id,
            user_ids=list(best_grant_by_user.keys()),
        )

        selected_grants = list(best_grant_by_user.values())
        if best_tenant_grant is not None:
            selected_grants.append(best_tenant_grant)
        ordered_grants = sorted(selected_grants, key=lambda row: row.created_at)
        shares = [
            AclShareResponse(
                id=grant.id,
                resource_type=resource_type,
                resource_id=resource_id,
                principal_type=grant.principal_type,
                shared_with_user_id=int(grant.principal_id)
                if grant.principal_type == ACL_PRINCIPAL_USER and str(grant.principal_id).isdigit()
                else None,
                shared_with_username=username_map.get(int(grant.principal_id))
                if grant.principal_type == ACL_PRINCIPAL_USER and str(grant.principal_id).isdigit()
                else None,
                permission=self._normalize_display_permission(grant.permission),
                shared_by=grant.created_by,
                created_at=grant.created_at.isoformat(),
            )
            for grant in ordered_grants
        ]
        return AclShareListResponse(
            shares=shares,
            can_manage=can_manage,
            owner_user_id=owner_id,
            owner_username=owner_username,
        )

    async def list_candidates(
        self,
        *,
        actor: ActorContext,
        resource_type: AclShareResourceType,
        resource_id: int,
        query: str,
        limit: int,
    ) -> list[AclShareCandidateResponse]:
        await self.require_owner_or_manage(actor=actor, resource_type=resource_type, resource_id=resource_id)
        rows = await self._grants.list_share_candidate_users(
            tenant_id=actor.tenant_id,
            resource_type=resource_type,
            resource_id=resource_id,
            requester_user_id=actor.user_id,
            query=query,
            limit=limit,
        )
        return [AclShareCandidateResponse(id=row_id, username=username) for row_id, username in rows]

    async def revoke_tenant(
        self,
        *,
        actor: ActorContext,
        resource_type: AclShareResourceType,
        resource_id: int,
    ) -> None:
        await self.require_owner_or_manage(actor=actor, resource_type=resource_type, resource_id=resource_id)
        deleted = await self._grants.delete_tenant_grants(
            tenant_id=actor.tenant_id,
            resource_type=resource_type,
            resource_id=resource_id,
        )
        if not deleted:
            raise ResourceNotFoundError("Organization-wide share not found")
        await record_acl_share_revoke(
            self._db,
            tenant_id=actor.tenant_id,
            actor_user_id=actor.user_id,
            resource_type=resource_type,
            resource_id=resource_id,
            principal_type=ACL_PRINCIPAL_TENANT,
        )

    async def revoke_user(
        self,
        *,
        actor: ActorContext,
        resource_type: AclShareResourceType,
        resource_id: int,
        user_id: int,
    ) -> None:
        await self.require_owner_or_manage(actor=actor, resource_type=resource_type, resource_id=resource_id)
        deleted = await self._grants.delete_user_grants(
            tenant_id=actor.tenant_id,
            resource_type=resource_type,
            resource_id=resource_id,
            user_id=user_id,
        )
        if not deleted:
            raise ResourceNotFoundError(f"Share not found for user {user_id}")
        await record_acl_share_revoke(
            self._db,
            tenant_id=actor.tenant_id,
            actor_user_id=actor.user_id,
            resource_type=resource_type,
            resource_id=resource_id,
            principal_type=ACL_PRINCIPAL_USER,
            shared_with_user_id=user_id,
        )
