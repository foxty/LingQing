"""HTTP routes for per-user workspace preview (owner-only draft viewing)."""

from __future__ import annotations

from pathlib import PurePosixPath

from fastapi import APIRouter, Depends, HTTPException, Query, Response

from apps.shared.common.exceptions import ValidationError
from apps.shared.common.mime import guess_media_type
from apps.shared.core.auth import get_current_user
from apps.shared.schemas.user import UserDTO
from apps.shared.user_workspace.service import UserWorkspaceService

router = APIRouter(prefix="/user-workspace", tags=["user-workspace"])


def _workspace_service(current_user: UserDTO) -> UserWorkspaceService:
    return UserWorkspaceService.for_actor(tenant_id=current_user.tenant_id, user_id=current_user.id)


@router.get("/files")
async def list_user_workspace_files(
    path_prefix: str = Query("", description="Optional subdirectory scope"),
    name_glob: str | None = Query(None, description="Basename glob filter"),
    max_files: int = Query(200, ge=1, le=500),
    immediate: bool = Query(
        True,
        description="When true, list only direct children of path_prefix (workbench explorer).",
    ),
    current_user: UserDTO = Depends(get_current_user),
):
    """List files in the current user's workspace (for workbench viewer)."""
    service = _workspace_service(current_user)
    try:
        return service.list_files(
            path_prefix=path_prefix,
            name_glob=name_glob,
            max_files=max_files,
            immediate=immediate,
        )
    except ValidationError as e:
        raise HTTPException(status_code=400, detail=e.message) from e


@router.get("/preview/{asset_path:path}")
async def preview_user_workspace_file(
    asset_path: str,
    current_user: UserDTO = Depends(get_current_user),
):
    """Serve one workspace file to the browser for owner-only iframe preview."""
    service = _workspace_service(current_user)
    try:
        payload = service.read_preview_bytes(asset_path)
    except ValidationError as e:
        raise HTTPException(status_code=404, detail=e.message) from e
    return Response(
        content=payload,
        media_type=guess_media_type(asset_path),
        headers={"Cache-Control": "no-store"},
    )


@router.get("/download/{asset_path:path}")
async def download_user_workspace_file(
    asset_path: str,
    current_user: UserDTO = Depends(get_current_user),
):
    """Download one workspace file as an attachment (owner only)."""
    service = _workspace_service(current_user)
    try:
        payload = service.read_file_as_binary(asset_path)
    except ValidationError as e:
        raise HTTPException(status_code=404, detail=e.message) from e
    filename = PurePosixPath(asset_path).name.replace('"', "")
    return Response(
        content=payload,
        media_type=guess_media_type(asset_path),
        headers={
            "Cache-Control": "no-store",
            "Content-Disposition": f'attachment; filename="{filename}"',
        },
    )
