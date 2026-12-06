"""Shared ACL share management routes for non-artifact resources."""

from fastapi import APIRouter, Depends, Path, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from apps.shared.authz.acl_share_dtos import (
    AclShareCandidateResponse,
    AclShareListResponse,
    AclShareRequest,
    AclShareResponse,
)
from apps.shared.authz.acl_share_service import AclShareService
from apps.shared.common.domain.actor import ActorContext
from apps.shared.common.domain.types import AclShareResourceType
from apps.shared.core.auth import get_current_user
from apps.shared.infra.db.session import get_db
from apps.shared.schemas.user import UserDTO

router = APIRouter(prefix="/acl-shares", tags=["acl-shares"])

# Re-export DTOs for backward-compatible test and import paths.
__all__ = [
    "AclShareCandidateResponse",
    "AclShareListResponse",
    "AclShareRequest",
    "AclShareResponse",
    "router",
]


def _service(db: AsyncSession) -> AclShareService:
    return AclShareService.create(db)


def _actor(current_user: UserDTO) -> ActorContext:
    return ActorContext(
        tenant_id=current_user.tenant_id,
        user_id=current_user.id,
        user_role=current_user.role,
    )


@router.post(
    "/{resource_type}/{resource_id}/shares", response_model=AclShareResponse, status_code=status.HTTP_201_CREATED
)
async def share_resource(
    resource_type: AclShareResourceType,
    resource_id: int,
    request: AclShareRequest,
    current_user: UserDTO = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    response = await _service(db).share(
        actor=_actor(current_user),
        resource_type=resource_type,
        resource_id=resource_id,
        request=request,
    )
    await db.commit()
    return response


@router.get("/{resource_type}/{resource_id}/shares", response_model=AclShareListResponse)
async def list_resource_shares(
    resource_type: AclShareResourceType,
    resource_id: int,
    current_user: UserDTO = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await _service(db).list_shares(
        actor=_actor(current_user),
        resource_type=resource_type,
        resource_id=resource_id,
    )


@router.get("/{resource_type}/{resource_id}/candidates", response_model=list[AclShareCandidateResponse])
async def list_share_candidates(
    resource_type: AclShareResourceType,
    resource_id: int,
    q: str = Query(default="", description="Username keyword for autocomplete search"),
    limit: int = Query(default=20, ge=1, le=50, description="Maximum number of candidates to return"),
    current_user: UserDTO = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await _service(db).list_candidates(
        actor=_actor(current_user),
        resource_type=resource_type,
        resource_id=resource_id,
        query=q,
        limit=limit,
    )


@router.delete("/{resource_type}/{resource_id}/shares/tenant", status_code=status.HTTP_204_NO_CONTENT)
async def revoke_tenant_share(
    resource_type: AclShareResourceType,
    resource_id: int,
    current_user: UserDTO = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    await _service(db).revoke_tenant(
        actor=_actor(current_user),
        resource_type=resource_type,
        resource_id=resource_id,
    )
    await db.commit()


@router.delete("/{resource_type}/{resource_id}/shares/{user_id}", status_code=status.HTTP_204_NO_CONTENT)
async def revoke_resource_share(
    resource_type: AclShareResourceType,
    resource_id: int,
    user_id: int = Path(..., description="User ID to revoke share from"),
    current_user: UserDTO = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    await _service(db).revoke_user(
        actor=_actor(current_user),
        resource_type=resource_type,
        resource_id=resource_id,
        user_id=user_id,
    )
    await db.commit()