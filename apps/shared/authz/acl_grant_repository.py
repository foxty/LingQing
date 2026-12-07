"""Persistence for ACL share grants and resource_acl rows."""

from __future__ import annotations

from sqlalchemy import delete, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from apps.shared.authz.acl_principals import sqlalchemy_acl_principal_match_filters
from apps.shared.common.domain.types import (
    ACL_EFFECT_ALLOW,
    ACL_PERMISSION_MANAGE,
    ACL_PERMISSION_READ,
    ACL_PERMISSION_WRITE,
    ACL_PRINCIPAL_TENANT,
    ACL_PRINCIPAL_USER,
    RESOURCE_ACL_STATUS_ACTIVE,
    AclShareResourceType,
    acl_tenant_principal_id,
)
from apps.shared.infra.db.models import AclGrant, ResourceAcl, User


class AclGrantRepository:
    def __init__(self, db: AsyncSession) -> None:
        self._db = db

    async def ensure_resource_acl(
        self,
        *,
        tenant_id: int,
        resource_type: AclShareResourceType,
        resource_id: int,
        owner_id: int | None,
    ) -> None:
        stmt = select(ResourceAcl).where(
            ResourceAcl.tenant_id == tenant_id,
            ResourceAcl.resource_type == resource_type,
            ResourceAcl.resource_id == resource_id,
        )
        resource_acl = (await self._db.execute(stmt)).scalar_one_or_none()

        if resource_acl is None:
            self._db.add(
                ResourceAcl(
                    tenant_id=tenant_id,
                    resource_type=resource_type,
                    resource_id=resource_id,
                    owner_id=owner_id,
                    status=RESOURCE_ACL_STATUS_ACTIVE,
                )
            )
            await self._db.flush()
            return

        if resource_acl.owner_id is None and owner_id is not None:
            resource_acl.owner_id = owner_id
        if resource_acl.status != RESOURCE_ACL_STATUS_ACTIVE:
            resource_acl.status = RESOURCE_ACL_STATUS_ACTIVE
        await self._db.flush()

    async def delete_grants_for_principal(
        self,
        *,
        tenant_id: int,
        resource_type: AclShareResourceType,
        resource_id: int,
        principal_type: str,
        principal_id: str,
    ) -> None:
        stmt = delete(AclGrant).where(
            AclGrant.tenant_id == tenant_id,
            AclGrant.resource_type == resource_type,
            AclGrant.resource_id == resource_id,
            AclGrant.principal_type == principal_type,
            AclGrant.principal_id == principal_id,
        )
        await self._db.execute(stmt)

    async def add_allow_grant(
        self,
        *,
        tenant_id: int,
        resource_type: AclShareResourceType,
        resource_id: int,
        principal_type: str,
        principal_id: str,
        permission: str,
        created_by: int | None,
    ) -> AclGrant:
        grant = AclGrant(
            tenant_id=tenant_id,
            resource_type=resource_type,
            resource_id=resource_id,
            principal_type=principal_type,
            principal_id=principal_id,
            permission=permission,
            effect=ACL_EFFECT_ALLOW,
            created_by=created_by,
        )
        self._db.add(grant)
        await self._db.flush()
        return grant

    async def list_share_allow_grants(
        self,
        *,
        tenant_id: int,
        resource_type: AclShareResourceType,
        resource_id: int,
    ) -> list[AclGrant]:
        stmt = select(AclGrant).where(
            AclGrant.tenant_id == tenant_id,
            AclGrant.resource_type == resource_type,
            AclGrant.resource_id == resource_id,
            AclGrant.principal_type.in_((ACL_PRINCIPAL_USER, ACL_PRINCIPAL_TENANT)),
            AclGrant.effect == ACL_EFFECT_ALLOW,
            AclGrant.permission.in_((ACL_PERMISSION_READ, ACL_PERMISSION_WRITE, ACL_PERMISSION_MANAGE)),
        )
        return list((await self._db.execute(stmt)).scalars().all())

    async def delete_tenant_grants(
        self,
        *,
        tenant_id: int,
        resource_type: AclShareResourceType,
        resource_id: int,
    ) -> int:
        stmt = delete(AclGrant).where(
            AclGrant.tenant_id == tenant_id,
            AclGrant.resource_type == resource_type,
            AclGrant.resource_id == resource_id,
            AclGrant.principal_type == ACL_PRINCIPAL_TENANT,
            AclGrant.principal_id == acl_tenant_principal_id(tenant_id),
        )
        result = await self._db.execute(stmt)
        return int(result.rowcount or 0)

    async def delete_user_grants(
        self,
        *,
        tenant_id: int,
        resource_type: AclShareResourceType,
        resource_id: int,
        user_id: int,
    ) -> int:
        stmt = delete(AclGrant).where(
            AclGrant.tenant_id == tenant_id,
            AclGrant.resource_type == resource_type,
            AclGrant.resource_id == resource_id,
            AclGrant.principal_type == ACL_PRINCIPAL_USER,
            AclGrant.principal_id == str(user_id),
        )
        result = await self._db.execute(stmt)
        return int(result.rowcount or 0)

    async def list_shared_user_ids(
        self,
        *,
        tenant_id: int,
        resource_type: AclShareResourceType,
        resource_id: int,
    ) -> set[int]:
        shared_user_stmt = select(AclGrant.principal_id).where(
            AclGrant.tenant_id == tenant_id,
            AclGrant.resource_type == resource_type,
            AclGrant.resource_id == resource_id,
            AclGrant.principal_type == ACL_PRINCIPAL_USER,
            AclGrant.effect == ACL_EFFECT_ALLOW,
        )
        return {
            int(principal_id)
            for principal_id in (await self._db.execute(shared_user_stmt)).scalars().all()
            if str(principal_id).isdigit()
        }

    async def actor_has_allow_grant(
        self,
        *,
        tenant_id: int,
        user_id: int,
        user_role: str | None,
        resource_type: AclShareResourceType,
        resource_id: int,
    ) -> bool:
        principal_filters = sqlalchemy_acl_principal_match_filters(
            tenant_id=tenant_id,
            user_id=user_id,
            user_role=user_role,
        )
        grant_stmt = select(AclGrant.id).where(
            AclGrant.tenant_id == tenant_id,
            AclGrant.resource_type == resource_type,
            AclGrant.resource_id == resource_id,
            AclGrant.effect == ACL_EFFECT_ALLOW,
            or_(*principal_filters),
        )
        return (await self._db.execute(grant_stmt)).scalar_one_or_none() is not None

    async def get_usernames_by_user_ids(self, *, tenant_id: int, user_ids: list[int]) -> dict[int, str | None]:
        if not user_ids:
            return {}
        users_stmt = select(User.id, User.username).where(
            User.id.in_(user_ids),
            User.tenant_id == tenant_id,
        )
        user_rows = (await self._db.execute(users_stmt)).all()
        return {row.id: row.username for row in user_rows}

    async def get_user_in_tenant(self, *, tenant_id: int, user_id: int) -> tuple[int, str] | None:
        user_stmt = select(User.id, User.username).where(
            User.id == user_id,
            User.tenant_id == tenant_id,
        )
        row = (await self._db.execute(user_stmt)).one_or_none()
        if row is None:
            return None
        return row.id, row.username

    async def list_share_candidate_users(
        self,
        *,
        tenant_id: int,
        resource_type: AclShareResourceType,
        resource_id: int,
        requester_user_id: int,
        query: str,
        limit: int,
    ) -> list[tuple[int, str]]:
        shared_user_ids = await self.list_shared_user_ids(
            tenant_id=tenant_id,
            resource_type=resource_type,
            resource_id=resource_id,
        )

        stmt = select(User.id, User.username).where(
            User.tenant_id == tenant_id,
            User.id != requester_user_id,
        )
        if shared_user_ids:
            stmt = stmt.where(User.id.not_in(shared_user_ids))

        normalized_query = query.strip().lower()
        if normalized_query:
            stmt = stmt.where(func.lower(User.username).like(f"%{normalized_query}%"))

        stmt = stmt.order_by(User.username.asc()).limit(limit)
        rows = (await self._db.execute(stmt)).all()
        return [(row.id, row.username) for row in rows]
