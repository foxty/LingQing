"""Adapters for report domain conversions."""

from apps.shared.infra.db.models import Report
from apps.shared.report.domain import (
    ReportDomain,
    ReportFormat,
    is_workspace_report,
    report_storage_profile,
)
from apps.shared.report.schemas import ReportDTO, ReportListSummary, ReportResponse


def db_report_to_domain(db_report: Report) -> ReportDomain:
    """Convert Report DB model to ReportDomain."""
    report_format = db_report.format if isinstance(db_report.format, ReportFormat) else ReportFormat(db_report.format)
    return ReportDomain(
        id=db_report.id,
        tenant_id=db_report.tenant_id,
        owner_id=db_report.owner_id,
        source_thread_id=db_report.source_thread_id,
        title=db_report.title,
        content=db_report.content,
        format=report_format,
        status=db_report.status,
        report_metadata=db_report.report_metadata,
        created_at=db_report.created_at,
        updated_at=db_report.updated_at,
        owner_username=db_report.owner_user.username if db_report.owner_user else None,
    )


def domain_report_to_dto(report: ReportDomain) -> ReportDTO:
    """Convert ReportDomain to ReportDTO."""
    return ReportDTO(
        id=report.id,
        tenant_id=report.tenant_id,
        owner_id=report.owner_id,
        source_thread_id=report.source_thread_id,
        title=report.title,
        content=report.content,
        format=report.format,
        status=report.status,
        report_metadata=report.report_metadata,
        created_at=report.created_at,
        updated_at=report.updated_at,
        owner_username=report.owner_username,
    )


def report_dto_to_list_summary(dto: ReportDTO) -> ReportListSummary:
    """Map a report DTO to a list-tool summary (storage from domain profile, not ad hoc keys)."""
    fmt = dto.format if isinstance(dto.format, ReportFormat) else ReportFormat(dto.format)
    return ReportListSummary(
        report_id=dto.id,
        title=dto.title,
        format=fmt,
        storage=report_storage_profile(dto.report_metadata),
        report_url=f"/reports/{dto.id}",
        owner_id=dto.owner_id,
        updated_at=dto.updated_at.isoformat() if dto.updated_at else None,
    )


def report_dto_to_response(dto: ReportDTO) -> ReportResponse:
    """Map service DTO to public API response (metadata alias, workspace content trim)."""
    content = dto.content
    meta = dto.report_metadata or {}
    if is_workspace_report(meta) and not content.strip():
        summary = meta.get("summary")
        if isinstance(summary, str) and summary.strip():
            content = summary
    return ReportResponse(
        id=dto.id,
        owner_id=dto.owner_id,
        title=dto.title,
        content=content,
        format=dto.format,
        source_thread_id=dto.source_thread_id,
        metadata=meta,
        created_at=dto.created_at,
        updated_at=dto.updated_at,
        owner_username=dto.owner_username,
    )
