"""DTO schemas for report APIs."""

from dataclasses import dataclass
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

from apps.shared.artifact.schemas import Artifact
from apps.shared.report.domain import REPORT_TITLE_MAX_LENGTH, ReportFormat, ReportStorageProfile


class ReportDTO(BaseModel):
    """Service-layer DTO for report transfer between repository/service/router."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    tenant_id: int
    owner_id: int
    source_thread_id: str | None
    title: str
    content: str
    format: ReportFormat
    status: str
    report_metadata: dict = Field(default_factory=dict)
    created_at: datetime
    updated_at: datetime
    owner_username: str | None = None


@dataclass
class ReportCreateWithArtifactResult:
    """Result model for report creation with optional thread-level artifact link."""

    report: ReportDTO
    artifact: Artifact | None = None


class PublishWorkspaceReportRequest(BaseModel):
    """Publish a workspace HTML entry as a durable report."""

    title: str = Field(..., min_length=1, max_length=REPORT_TITLE_MAX_LENGTH)
    entry_path: str = Field(..., min_length=1, description="Relative path to HTML entry under user workspace")
    thread_id: str | None = Field(None, description="Optional thread to link artifact")
    summary: str | None = Field(None, max_length=2000, description="Optional short summary stored on the report row")


class ReportResponse(BaseModel):
    """Public report contract for HTTP APIs and agent tools (list/get/create/update)."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    owner_id: int
    title: str
    content: str
    format: ReportFormat
    source_thread_id: str | None
    storage: ReportStorageProfile
    metadata: dict = Field(default_factory=dict)
    report_url: str
    created_at: datetime
    updated_at: datetime
    owner_username: str | None = None


class PublishWorkspaceReportResponse(BaseModel):
    """Response after publishing a workspace-backed report."""

    report: ReportResponse
    report_url: str
    artifact_id: int | None = None


class WorkspacePublishStatusResponse(BaseModel):
    """Whether a workspace entry path is already published as a report."""

    entry_path: str
    published: bool
    report_id: int | None = None
    report_url: str | None = None
    title: str | None = None


class RefreshWorkspaceReportRequest(BaseModel):
    """Recompute published static asset closure for an existing workspace-backed report."""

    entry_path: str = Field(..., min_length=1, description="Workspace HTML entry path (must match published report)")


class RefreshWorkspaceReportResponse(BaseModel):
    """Result after refreshing workspace report metadata."""

    report: ReportResponse
    report_url: str
    published_assets_count: int
