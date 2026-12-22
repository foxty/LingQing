"""Domain models for report resources."""

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum

from apps.shared.common.domain.base_domain_model import BaseDomainModel


class ReportFormat(StrEnum):
    """Supported report content formats."""

    MARKDOWN = "markdown"
    HTML = "html"


VALID_REPORT_FORMATS = {ReportFormat.MARKDOWN, ReportFormat.HTML}

# Library / list display cap (DB reports.title column may be wider).
REPORT_TITLE_MAX_LENGTH = 120

REPORT_STORAGE_INLINE = "inline"
REPORT_STORAGE_WORKSPACE = "workspace"


class ReportStorageProfile(StrEnum):
    """How report body/assets are stored (metadata ``storage`` profile)."""

    INLINE = REPORT_STORAGE_INLINE
    WORKSPACE = REPORT_STORAGE_WORKSPACE


REPORT_METADATA_STORAGE = "storage"
REPORT_METADATA_ENTRY_PATH = "entry_path"
REPORT_METADATA_BASE_PATH = "base_path"


def report_storage_profile(report_metadata: dict | None) -> ReportStorageProfile:
    """Return storage profile from report metadata."""
    meta = report_metadata or {}
    storage = meta.get(REPORT_METADATA_STORAGE, REPORT_STORAGE_INLINE)
    if storage == REPORT_STORAGE_WORKSPACE:
        return ReportStorageProfile.WORKSPACE
    return ReportStorageProfile.INLINE


def is_workspace_report(report_metadata: dict | None) -> bool:
    return report_storage_profile(report_metadata) == REPORT_STORAGE_WORKSPACE


def report_format_str(value: ReportFormat | str) -> str:
    return value.value if hasattr(value, "value") else str(value)


@dataclass
class ReportDomain(BaseDomainModel):
    """Domain model for persisted reports."""

    id: int
    tenant_id: int
    owner_id: int
    source_thread_id: str | None
    title: str
    content: str
    format: ReportFormat
    status: str
    report_metadata: dict
    created_at: datetime
    updated_at: datetime
    owner_username: str | None = None
