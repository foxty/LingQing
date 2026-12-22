"""Unit tests for report DTO adapters."""

from datetime import datetime, timezone

from apps.shared.report.adapters import report_dto_to_response
from apps.shared.report.domain import REPORT_METADATA_ENTRY_PATH, REPORT_METADATA_STORAGE, REPORT_STORAGE_WORKSPACE
from apps.shared.report.schemas import ReportDTO


def _dto(**overrides) -> ReportDTO:
    base = {
        "id": 32,
        "tenant_id": 1,
        "owner_id": 1,
        "source_thread_id": "thread_1",
        "title": "index",
        "content": "",
        "format": "html",
        "status": "active",
        "report_metadata": {
            REPORT_METADATA_STORAGE: REPORT_STORAGE_WORKSPACE,
            REPORT_METADATA_ENTRY_PATH: "threads/deck/index.html",
            "summary": "Deck blurb",
            "published_assets": ["threads/deck/index.html"],
        },
        "created_at": datetime(2026, 1, 1, tzinfo=timezone.utc),
        "updated_at": datetime(2026, 1, 2, tzinfo=timezone.utc),
        "owner_username": "owner",
    }
    base.update(overrides)
    return ReportDTO(**base)


def test_report_dto_to_response_workspace_metadata_and_storage() -> None:
    response = report_dto_to_response(_dto())

    assert response.id == 32
    assert response.storage.value == "workspace"
    assert response.metadata["entry_path"] == "threads/deck/index.html"
    assert response.content == "Deck blurb"
    assert response.report_url == "/reports/32"


def test_report_dto_to_response_list_omits_body_keeps_metadata() -> None:
    response = report_dto_to_response(_dto(), include_content=False)

    assert response.content == ""
    assert response.metadata["storage"] == "workspace"
    assert response.storage.value == "workspace"


def test_report_dto_to_response_inline_markdown() -> None:
    response = report_dto_to_response(
        _dto(
            format="markdown",
            content="# Body",
            report_metadata={"length": 6},
        )
    )

    assert response.storage.value == "inline"
    assert response.content == "# Body"
    assert response.metadata == {"length": 6}