"""User learned memory API (current user)."""

from fastapi import APIRouter, Depends, status
from sqlalchemy.ext.asyncio import AsyncSession

from apps.shared.common.exceptions import ResourceNotFoundError
from apps.shared.core.auth import get_current_user
from apps.shared.infra.db.session import get_db
from apps.shared.schemas.user import UserDTO
from apps.tenant_app_service.user_memory.dtos import UserMemoryItemDTO, UserMemoryListResponse, UserMemoryUpdateRequest
from apps.tenant_app_service.user_memory.services import UserMemoryService

router = APIRouter(prefix="/auth/profile/memories", tags=["user-memories"], include_in_schema=False)


@router.get("", response_model=UserMemoryListResponse)
async def list_my_memories(
    current_user: UserDTO = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    service = UserMemoryService(db, current_user.tenant_id)
    items = await service.list_active_items(current_user.id)
    return UserMemoryListResponse(items=items, total=len(items))


@router.patch("/{item_id}", response_model=UserMemoryItemDTO)
async def edit_my_memory(
    item_id: int,
    request: UserMemoryUpdateRequest,
    current_user: UserDTO = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    service = UserMemoryService(db, current_user.tenant_id)
    return await service.edit_item(current_user.id, item_id, content=request.content)


@router.delete("/{item_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_my_memory(
    item_id: int,
    current_user: UserDTO = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    service = UserMemoryService(db, current_user.tenant_id)
    if not await service.delete_item(current_user.id, item_id):
        raise ResourceNotFoundError("Memory not found")
