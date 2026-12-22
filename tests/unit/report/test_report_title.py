"""Unit tests for workspace report title helpers."""

from apps.shared.report.domain import REPORT_TITLE_MAX_LENGTH
from apps.shared.report.title import (
    extract_html_document_title,
    resolve_workspace_report_title,
    sanitize_report_title,
)


def test_sanitize_report_title() -> None:
    assert sanitize_report_title("  Next-Gen   Launch  ") == "Next-Gen Launch"
    assert sanitize_report_title("") == "Report"
    assert len(sanitize_report_title("x" * 600)) == REPORT_TITLE_MAX_LENGTH


def test_extract_html_document_title() -> None:
    html = "<html><head><title>Next-Gen Launch · HLSD</title></head></html>"
    assert extract_html_document_title(html) == "Next-Gen Launch · HLSD"


def test_resolve_workspace_report_title_uses_html_for_placeholder() -> None:
    html = "<html><head><title>Deck Title</title></head><body></body></html>"
    assert (
        resolve_workspace_report_title(requested_title="index", html_content=html) == "Deck Title"
    )


def test_extract_html_document_title_returns_none_without_title_tag() -> None:
    assert extract_html_document_title("<html><body>no head</body></html>") is None
    assert extract_html_document_title("") is None


def test_resolve_workspace_report_title_honors_explicit_title() -> None:
    html = "<html><head><title>Ignored</title></head></html>"
    assert (
        resolve_workspace_report_title(
            requested_title="Custom Library Name",
            html_content=html,
        )
        == "Custom Library Name"
    )