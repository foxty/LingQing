"""Service layer for persisted reports."""

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from apps.shared.artifact.access import ArtifactAccessGuard
from apps.shared.artifact.domain import ArtifactType
from apps.shared.artifact.lifecycle import ArtifactLifecycle
from apps.shared.artifact.schemas import Artifact
from apps.shared.authz.acl_share_config import actor_has_resource_manage_bypass
from apps.shared.chart.access import validate_embedded_chart_ids
from apps.shared.chart.embed import embedded_chart_ids_from_content, merge_embedded_chart_ids_metadata
from apps.shared.common.domain.actor import ActorContext
from apps.shared.common.exceptions import AuthorizationError, ResourceNotFoundError, ValidationError
from apps.shared.core.transaction import transaction
from apps.shared.infra.db.models import ChatThread
from apps.shared.report.adapters import domain_report_to_dto
from apps.shared.report.domain import (
    REPORT_STORAGE_WORKSPACE,
    is_workspace_report,
    report_format_str,
)
from apps.shared.report.repository import ReportRepository
from apps.shared.report.schemas import ReportCreateWithArtifactResult, ReportDTO
from apps.shared.report.title import resolve_workspace_report_title, sanitize_report_title
from apps.shared.report.workspace import (
    REPORT_METADATA_PUBLISHED_ASSETS,
    build_workspace_report_metadata,
    require_workspace_html_entry_path,
)
from apps.shared.report.workspace_asset_closure import (
    authorize_workspace_report_asset,
    compute_published_workspace_assets,
)
from apps.shared.user_workspace.domain import normalize_workspace_relative_path
from apps.shared.user_workspace.service import UserWorkspaceService


class ReportService:
    """Business service for report CRUD."""

    def __init__(self, tenant_id: int, report_repo: ReportRepository, db: AsyncSession):
        self.tenant_id = tenant_id
        self.report_repo = report_repo
        self.db = db
        self.artifacts = ArtifactLifecycle(
            db=db,
            tenant_id=tenant_id,
            artifact_type=ArtifactType.REPORT,
            entity_repo=report_repo,
        )

    @classmethod
    def create(cls, tenant_id: int, db_session: AsyncSession) -> "ReportService":
        return cls(tenant_id=tenant_id, report_repo=ReportRepository(db_session), db=db_session)

    def _report_guard(self, actor: ActorContext) -> ArtifactAccessGuard:
        return ArtifactAccessGuard(
            db=self.db,
            tenant_id=actor.tenant_id,
            user_id=actor.user_id,
            user_role=actor.user_role,
            artifact_type=ArtifactType.REPORT.value,
        )

    async def _has_manage_bypass(self, *, actor: ActorContext) -> bool:
        return await actor_has_resource_manage_bypass(
            self.db,
            tenant_id=actor.tenant_id,
            user_role=actor.user_role,
            resource_type=ArtifactType.REPORT.value,
        )

    async def _workspace_report_for_entry(self, *, owner_id: int, entry_path: str):
        normalized = normalize_workspace_relative_path(entry_path)
        return await self.report_repo.find_workspace_report_by_entry_path(
            tenant_id=self.tenant_id,
            owner_id=owner_id,
            entry_path=normalized,
        )

    async def _snapshot_workspace_html_report_metadata(
        self,
        *,
        actor: ActorContext,
        workspace: UserWorkspaceService,
        normalized_entry: str,
        base_metadata: dict | None = None,
        summary: str | None = None,
    ) -> dict:
        """Read workspace HTML entry and build metadata (asset closure + chart embed ids)."""
        try:
            entry_content = workspace.read_file(normalized_entry)
        except ValidationError as e:
            raise ResourceNotFoundError(f"Workspace entry not found: {normalized_entry}") from e

        chart_ids = embedded_chart_ids_from_content(entry_content, format="html")
        await validate_embedded_chart_ids(
            db=self.db,
            tenant_id=self.tenant_id,
            actor=actor,
            chart_ids=chart_ids,
        )

        published_assets = compute_published_workspace_assets(
            entry_path=normalized_entry,
            read_file_bytes=workspace.read_file_bytes,
        )
        if base_metadata is None:
            meta = build_workspace_report_metadata(entry_path=normalized_entry, summary=summary)
        else:
            meta = dict(base_metadata)
        meta[REPORT_METADATA_PUBLISHED_ASSETS] = published_assets
        return merge_embedded_chart_ids_metadata(entry_content, meta, format="html")

    async def _assert_thread_owned_by(self, thread_id: str | None, owner_id: int) -> None:
        if not thread_id:
            return
        thread_result = await self.db.execute(select(ChatThread).where(ChatThread.id == thread_id))
        thread = thread_result.scalar_one_or_none()
        if not thread or thread.tenant_id != self.tenant_id:
            raise ResourceNotFoundError(f"Thread {thread_id} not found")
        if thread.user_id != owner_id:
            raise AuthorizationError("Access denied")

    async def _link_report_artifact(
        self,
        *,
        report_dto: ReportDTO,
        owner_id: int,
        thread_id: str | None,
        artifact_metadata: dict,
    ) -> Artifact:
        await self._assert_thread_owned_by(thread_id, owner_id)
        linked = await self.artifacts.link_on_create(
            resource_id=report_dto.id,
            owner_id=owner_id,
            title=report_dto.title,
            url=f"/reports/{report_dto.id}/embed",
            thread_id=thread_id,
            metadata=artifact_metadata,
        )
        return Artifact.create_report(linked)

    async def require_read_access(self, *, report_id: int, actor: ActorContext) -> None:
        await self._report_guard(actor).require_read(resource_id=report_id)

    async def require_write_access(self, *, report_id: int, actor: ActorContext) -> None:
        await self._report_guard(actor).require_write(resource_id=report_id)

    async def require_owner_access(self, *, report_id: int, actor: ActorContext) -> None:
        await self._report_guard(actor).require_owner_or_manage(
            resource_id=report_id,
            allow_shared_write=False,
        )

    async def get_report_for_actor(self, report_id: int, *, actor: ActorContext) -> ReportDTO:
        await self.require_read_access(report_id=report_id, actor=actor)
        return await self._get_report(report_id)

    async def list_reports_for_actor(
        self,
        *,
        actor: ActorContext,
        limit: int = 50,
        offset: int = 0,
    ) -> list[ReportDTO]:
        has_manage = await self._has_manage_bypass(actor=actor)
        reports = await self.artifacts.list_entities(
            user_id=actor.user_id,
            has_manage=has_manage,
            limit=limit,
            offset=offset,
        )
        return [domain_report_to_dto(report) for report in reports]

    @transaction
    async def delete_report_for_actor(self, report_id: int, *, actor: ActorContext) -> None:
        await self.require_owner_access(report_id=report_id, actor=actor)
        has_manage = await self._has_manage_bypass(actor=actor)
        report = await self._get_report(report_id)
        if not has_manage and report.owner_id != actor.user_id:
            raise AuthorizationError("You do not have permission to delete this report")

        await self.artifacts.delete_cascade(resource_id=report_id)
        deleted = await self.report_repo.delete_by_id(report_id=report_id, tenant_id=self.tenant_id)
        if not deleted:
            raise ResourceNotFoundError(f"Report {report_id} not found")

    @transaction
    async def update_report_for_actor(
        self,
        report_id: int,
        *,
        actor: ActorContext,
        title: str | None = None,
        content: str | None = None,
        format: str | None = None,
        report_metadata: dict | None = None,
    ) -> ReportDTO:
        await self.require_owner_access(report_id=report_id, actor=actor)
        has_manage = await self._has_manage_bypass(actor=actor)
        report = await self._get_report(report_id)
        if not has_manage and report.owner_id != actor.user_id:
            raise AuthorizationError("You do not have permission to update this report")

        workspace_backed = is_workspace_report(report.report_metadata)
        if title is None and content is None and format is None and report_metadata is None:
            raise ValidationError(
                "At least one field must be updated.",
                details={"code": "REPORT_UPDATE_EMPTY"},
            )

        content_to_save = content
        merged_metadata = report_metadata
        format_to_save = format

        if workspace_backed:
            if format is not None and format != report_format_str(report.format):
                raise ValidationError(
                    "Format cannot be changed on workspace-backed reports.",
                    details={"code": "REPORT_WORKSPACE_FORMAT_IMMUTABLE"},
                )
            if content is not None:
                raise ValidationError(
                    "Workspace-backed reports store HTML in the workspace, not report content. "
                    "Update the library title only, or edit the workspace HTML entry.",
                    details={"code": "REPORT_WORKSPACE_CONTENT_IMMUTABLE"},
                )
        elif content is not None:
            content_format = report_format_str(format if format is not None else report.format)
            chart_ids = embedded_chart_ids_from_content(content, format=content_format)
            await validate_embedded_chart_ids(
                db=self.db,
                tenant_id=self.tenant_id,
                actor=actor,
                chart_ids=chart_ids,
            )
            base_meta = report_metadata if report_metadata is not None else report.report_metadata
            merged_metadata = merge_embedded_chart_ids_metadata(
                content,
                base_meta,
                format=content_format,
            )
        elif format is not None:
            format_to_save = format

        if title is not None:
            title = sanitize_report_title(title)

        updated_domain = await self.report_repo.update_report(
            report_id,
            title=title,
            content=content_to_save,
            format=format_to_save,
            report_metadata=merged_metadata,
        )
        if not updated_domain:
            raise ResourceNotFoundError(f"Report {report_id} not found")
        updated = domain_report_to_dto(updated_domain)
        if title is not None:
            await self.artifacts.update_title_for_resource(resource_id=report_id, title=updated.title)
        return updated

    @transaction
    async def create_report(
        self,
        title: str,
        content: str,
        owner_id: int,
        format: str = "markdown",
        thread_id: str | None = None,
        report_metadata: dict | None = None,
    ) -> ReportCreateWithArtifactResult:
        meta = merge_embedded_chart_ids_metadata(content, report_metadata, format=format)
        report = await self.report_repo.create_report(
            tenant_id=self.tenant_id,
            owner_id=owner_id,
            title=sanitize_report_title(title),
            content=content,
            format=format,
            source_thread_id=thread_id,
            report_metadata=meta,
        )

        report_dto = domain_report_to_dto(report)
        artifact_dto = await self._link_report_artifact(
            report_dto=report_dto,
            owner_id=owner_id,
            thread_id=thread_id,
            artifact_metadata={"report_id": report_dto.id, "format": report_dto.format},
        )

        return ReportCreateWithArtifactResult(report=report_dto, artifact=artifact_dto)

    @transaction
    async def publish_workspace_for_actor(
        self,
        *,
        actor: ActorContext,
        title: str,
        entry_path: str,
        thread_id: str | None = None,
        summary: str | None = None,
    ) -> ReportCreateWithArtifactResult:
        """Publish a workspace HTML entry file as a durable workspace-backed report.

        One report per ``entry_path`` per owner; duplicates are rejected (use status API / open in UI).
        """
        owner_id = actor.user_id
        normalized_entry = require_workspace_html_entry_path(entry_path)
        existing = await self._workspace_report_for_entry(
            owner_id=owner_id,
            entry_path=normalized_entry,
        )
        if existing:
            raise ValidationError(
                "This workspace file is already published as a report.",
                details={
                    "code": "REPORT_WORKSPACE_ALREADY_PUBLISHED",
                    "report_id": existing.id,
                    "report_url": f"/reports/{existing.id}",
                },
            )

        workspace = UserWorkspaceService.for_actor(tenant_id=self.tenant_id, user_id=owner_id)
        try:
            entry_content = workspace.read_file(normalized_entry)
        except ValidationError as e:
            raise ResourceNotFoundError(f"Workspace entry not found: {normalized_entry}") from e
        resolved_title = resolve_workspace_report_title(
            requested_title=title,
            html_content=entry_content,
        )
        meta = await self._snapshot_workspace_html_report_metadata(
            actor=actor,
            workspace=workspace,
            normalized_entry=normalized_entry,
            summary=summary,
        )
        body = (summary or "").strip()

        report = await self.report_repo.create_report(
            tenant_id=self.tenant_id,
            owner_id=owner_id,
            title=resolved_title,
            content=body,
            format="html",
            source_thread_id=thread_id,
            report_metadata=meta,
        )
        report_dto = domain_report_to_dto(report)

        format_value = report_format_str(report_dto.format)
        artifact_dto = await self._link_report_artifact(
            report_dto=report_dto,
            owner_id=owner_id,
            thread_id=thread_id,
            artifact_metadata={
                "report_id": report_dto.id,
                "format": format_value,
                "storage": REPORT_STORAGE_WORKSPACE,
            },
        )
        return ReportCreateWithArtifactResult(report=report_dto, artifact=artifact_dto)

    async def workspace_publish_status_for_actor(
        self,
        *,
        actor: ActorContext,
        entry_path: str,
    ) -> dict[str, object]:
        """Return whether the current user already published this workspace entry."""
        normalized_entry = require_workspace_html_entry_path(entry_path)
        existing = await self._workspace_report_for_entry(
            owner_id=actor.user_id,
            entry_path=normalized_entry,
        )
        if not existing:
            return {"entry_path": normalized_entry, "published": False}
        return {
            "entry_path": normalized_entry,
            "published": True,
            "report_id": existing.id,
            "report_url": f"/reports/{existing.id}",
            "title": existing.title,
        }

    @transaction
    async def refresh_workspace_report_for_actor(
        self,
        *,
        actor: ActorContext,
        entry_path: str,
    ) -> ReportDTO:
        """Recompute ``published_assets`` from the current workspace HTML entry tree."""
        normalized_entry = require_workspace_html_entry_path(entry_path)
        existing = await self._workspace_report_for_entry(
            owner_id=actor.user_id,
            entry_path=normalized_entry,
        )
        if not existing:
            raise ResourceNotFoundError(f"No workspace-backed report published for entry: {normalized_entry}")

        report_id = existing.id
        await self.require_owner_access(report_id=report_id, actor=actor)
        report = await self._get_report(report_id)
        if not is_workspace_report(report.report_metadata):
            raise ValidationError(
                "Report is not workspace-backed.",
                details={"code": "REPORT_NOT_WORKSPACE"},
            )

        workspace = UserWorkspaceService.for_owner(tenant_id=self.tenant_id, owner_id=report.owner_id)
        meta = await self._snapshot_workspace_html_report_metadata(
            actor=actor,
            workspace=workspace,
            normalized_entry=normalized_entry,
            base_metadata=report.report_metadata,
        )

        updated = await self.report_repo.update_report(
            report_id,
            report_metadata=meta,
        )
        if not updated:
            raise ResourceNotFoundError(f"Report {report_id} not found")
        return domain_report_to_dto(updated)

    async def read_workspace_asset_for_actor(
        self,
        *,
        report_id: int,
        asset_path: str,
        actor: ActorContext,
    ) -> tuple[bytes, str]:
        """Load bytes for a workspace-backed report asset after ACL checks."""
        await self.require_read_access(report_id=report_id, actor=actor)
        report = await self._get_report(report_id)
        if report.tenant_id != self.tenant_id:
            raise ResourceNotFoundError(f"Report {report_id} not found")

        if not is_workspace_report(report.report_metadata):
            raise ValidationError(
                "Report is not workspace-backed.",
                details={"code": "REPORT_NOT_WORKSPACE"},
            )

        workspace = UserWorkspaceService.for_owner(tenant_id=self.tenant_id, owner_id=report.owner_id)
        try:
            full_path = authorize_workspace_report_asset(
                report_metadata=report.report_metadata,
                asset_path=asset_path,
                read_file_bytes=workspace.read_file_bytes,
            )
            payload = workspace.read_file_bytes(full_path)
        except ValidationError as e:
            code = e.details.get("code") if isinstance(e.details, dict) else None
            if code == "REPORT_WORKSPACE_ASSET_FORBIDDEN":
                raise ResourceNotFoundError(f"Report asset not found: {asset_path}") from e
            raise ResourceNotFoundError(f"Report asset not found: {asset_path}") from e
        return payload, full_path

    async def _get_report(self, report_id: int) -> ReportDTO:
        report = await self.report_repo.get_by_id(report_id)
        if not report or report.tenant_id != self.tenant_id:
            raise ResourceNotFoundError(f"Report {report_id} not found")
        return domain_report_to_dto(report)
