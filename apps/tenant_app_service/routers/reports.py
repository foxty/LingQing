"""Report API routes.

Provides durable report resources that remain available even if the originating
thread is deleted. Access control for collaboration uses the artifacts API
(`/artifacts/{id}/shares`).
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from apps.shared.authz.ta_permissions import TenantAppPermissions
from apps.shared.authz.ta_rbac import role_has_permission
from apps.shared.common.domain.actor import ActorContext
from apps.shared.common.exceptions import AuthorizationError, ResourceNotFoundError, ValidationError
from apps.shared.common.mime import guess_media_type
from apps.shared.core.auth import get_current_user
from apps.shared.infra.db.session import get_db
from apps.shared.report.adapters import report_dto_to_response
from apps.shared.report.schemas import (
    PublishWorkspaceReportRequest,
    PublishWorkspaceReportResponse,
    ReportResponse,
    WorkspacePublishStatusResponse,
)
from apps.shared.report.service import ReportService
from apps.shared.report.untrusted_html_headers import REPORT_WORKSPACE_ASSET_RESPONSE_HEADERS
from apps.shared.report.workspace_asset_cookie import (
    issue_report_workspace_asset_token,
    set_report_workspace_asset_cookie,
    set_report_workspace_embed_cookie,
)
from apps.shared.schemas.user import UserDTO

router = APIRouter(prefix="/reports", tags=["reports"])


def _actor_ctx(current_user: UserDTO) -> ActorContext:
    return ActorContext(
        tenant_id=current_user.tenant_id,
        user_id=current_user.id,
        user_role=current_user.role,
    )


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
    try:
        return await service.workspace_publish_status_for_actor(actor=actor, entry_path=entry_path)
    except ValidationError as e:
        raise HTTPException(status_code=400, detail=e.message) from e


@router.post("/publish-workspace", response_model=PublishWorkspaceReportResponse, status_code=status.HTTP_201_CREATED)
async def publish_workspace_report(
    payload: PublishWorkspaceReportRequest,
    current_user: UserDTO = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    allowed = await role_has_permission(
        db=db,
        tenant_id=current_user.tenant_id,
        role_key=current_user.role,
        permission=TenantAppPermissions.REPORTS_WRITE,
    )
    if not allowed:
        raise HTTPException(status_code=403, detail="You do not have permission to publish reports")

    service = ReportService.create(tenant_id=current_user.tenant_id, db_session=db)
    actor = _actor_ctx(current_user)
    try:
        result = await service.publish_workspace_for_actor(
            actor=actor,
            title=payload.title,
            entry_path=payload.entry_path,
            thread_id=payload.thread_id,
            summary=payload.summary,
        )
    except AuthorizationError as e:
        raise HTTPException(status_code=403, detail=str(e)) from e
    except ResourceNotFoundError as e:
        raise HTTPException(status_code=404, detail=str(e)) from e
    except ValidationError as e:
        raise HTTPException(status_code=400, detail=e.message) from e

    await db.commit()
    response = report_dto_to_response(result.report)
    artifact_id = result.artifact.id if result.artifact else None
    return PublishWorkspaceReportResponse(
        report=response,
        report_url=f"/reports/{response.id}",
        artifact_id=artifact_id,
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
    request: Request,
    current_user: UserDTO = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Serve a file for a workspace-backed report (paths relative to published base_path)."""
    service = ReportService.create(tenant_id=current_user.tenant_id, db_session=db)
    try:
        payload, full_path, is_entry, capability_grants = await service.read_workspace_asset_for_actor(
            report_id=report_id,
            asset_path=asset_path,
            actor=_actor_ctx(current_user),
        )
    except AuthorizationError as e:
        raise HTTPException(status_code=403, detail=str(e)) from e
    except ResourceNotFoundError as e:
        raise HTTPException(status_code=404, detail=str(e)) from e
    except ValidationError as e:
        raise HTTPException(status_code=400, detail=e.message) from e

    response = Response(
        content=payload,
        media_type=guess_media_type(full_path),
        headers=REPORT_WORKSPACE_ASSET_RESPONSE_HEADERS,
    )
    if is_entry and capability_grants is not None:
        chart_ids, document_ids = capability_grants
        asset_token = issue_report_workspace_asset_token(
            report_id=report_id,
            tenant_id=current_user.tenant_id,
            user_id=current_user.id,
            chart_ids=chart_ids,
            document_ids=document_ids,
        )
        set_report_workspace_asset_cookie(response, report_id=report_id, token=asset_token, request=request)
        if chart_ids or document_ids:
            set_report_workspace_embed_cookie(response, report_id=report_id, token=asset_token, request=request)
    return response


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
