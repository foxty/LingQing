"""Report API routes.

Provides durable report resources that remain available even if the originating
thread is deleted. Access control for collaboration uses the artifacts API
(`/artifacts/{id}/shares`).
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from apps.shared.authz.ta_permissions import TenantAppPermissions
from apps.shared.authz.ta_rbac import role_has_permission
from apps.shared.common.domain.actor import ActorContext
from apps.shared.common.mime import guess_media_type
from apps.shared.core.auth import get_current_user
from apps.shared.infra.db.session import get_db
from apps.shared.report.adapters import report_dto_to_response
from apps.shared.report.schemas import (
    PublishWorkspaceReportRequest,
    PublishWorkspaceReportResponse,
    RefreshWorkspaceReportRequest,
    RefreshWorkspaceReportResponse,
    ReportResponse,
    WorkspacePublishStatusResponse,
)
from apps.shared.report.service import ReportService
from apps.shared.schemas.user import UserDTO

router = APIRouter(prefix="/reports", tags=["reports"])


def _actor_ctx(current_user: UserDTO) -> ActorContext:
    return ActorContext(
        tenant_id=current_user.tenant_id,
        user_id=current_user.id,
        user_role=current_user.role,
    )


async def _require_reports_write(*, db: AsyncSession, current_user: UserDTO) -> None:
    allowed = await role_has_permission(
        db=db,
        tenant_id=current_user.tenant_id,
        role_key=current_user.role,
        permission=TenantAppPermissions.REPORTS_WRITE,
    )
    if not allowed:
        raise HTTPException(status_code=403, detail="You do not have permission to manage reports")


@router.get("", response_model=list[ReportResponse])
async def list_my_reports(
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    current_user: UserDTO = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    service = ReportService.create(tenant_id=current_user.tenant_id, db_session=db)
    reports = await service.list_reports_for_actor(
        actor=_actor_ctx(current_user),
        limit=limit,
        offset=offset,
    )
    return [report_dto_to_response(report) for report in reports]


@router.get("/workspace-publish-status", response_model=WorkspacePublishStatusResponse)
async def workspace_publish_status(
    entry_path: str = Query(..., min_length=1, description="Workspace HTML entry path"),
    current_user: UserDTO = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    service = ReportService.create(tenant_id=current_user.tenant_id, db_session=db)
    actor = _actor_ctx(current_user)
    return await service.workspace_publish_status_for_actor(actor=actor, entry_path=entry_path)


@router.post("/publish-workspace", response_model=PublishWorkspaceReportResponse, status_code=status.HTTP_201_CREATED)
async def publish_workspace_report(
    payload: PublishWorkspaceReportRequest,
    current_user: UserDTO = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    await _require_reports_write(db=db, current_user=current_user)

    service = ReportService.create(tenant_id=current_user.tenant_id, db_session=db)
    actor = _actor_ctx(current_user)
    result = await service.publish_workspace_for_actor(
        actor=actor,
        title=payload.title,
        entry_path=payload.entry_path,
        thread_id=payload.thread_id,
        summary=payload.summary,
    )

    await db.commit()
    response = report_dto_to_response(result.report)
    artifact_id = result.artifact.id if result.artifact else None
    return PublishWorkspaceReportResponse(
        report=response,
        report_url=f"/reports/{response.id}",
        artifact_id=artifact_id,
    )


@router.post("/refresh-workspace", response_model=RefreshWorkspaceReportResponse)
async def refresh_workspace_report(
    payload: RefreshWorkspaceReportRequest,
    current_user: UserDTO = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    await _require_reports_write(db=db, current_user=current_user)

    service = ReportService.create(tenant_id=current_user.tenant_id, db_session=db)
    actor = _actor_ctx(current_user)
    report = await service.refresh_workspace_report_for_actor(
        actor=actor,
        entry_path=payload.entry_path,
    )

    await db.commit()
    response = report_dto_to_response(report)
    published = report.report_metadata.get("published_assets")
    asset_count = len(published) if isinstance(published, list) else 0
    return RefreshWorkspaceReportResponse(
        report=response,
        report_url=f"/reports/{response.id}",
        published_assets_count=asset_count,
    )


@router.get("/{report_id}", response_model=ReportResponse)
async def get_report(
    report_id: int,
    current_user: UserDTO = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    service = ReportService.create(tenant_id=current_user.tenant_id, db_session=db)
    report = await service.get_report_for_actor(report_id, actor=_actor_ctx(current_user))
    return report_dto_to_response(report)


@router.get("/{report_id}/workspace/{asset_path:path}")
async def get_report_workspace_asset(
    report_id: int,
    asset_path: str,
    current_user: UserDTO = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Serve a workspace file allowed for a published workspace-backed report."""
    service = ReportService.create(tenant_id=current_user.tenant_id, db_session=db)
    payload, full_path = await service.read_workspace_asset_for_actor(
        report_id=report_id,
        asset_path=asset_path,
        actor=_actor_ctx(current_user),
    )

    return Response(
        content=payload,
        media_type=guess_media_type(full_path),
        headers={"Cache-Control": "private, max-age=60"},
    )


@router.delete("/{report_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_report(
    report_id: int,
    current_user: UserDTO = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    service = ReportService.create(tenant_id=current_user.tenant_id, db_session=db)
    await service.delete_report_for_actor(
        report_id=report_id,
        actor=_actor_ctx(current_user),
    )
    await db.commit()
