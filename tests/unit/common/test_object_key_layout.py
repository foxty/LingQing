"""Tests for canonical tenant object key layout."""

from __future__ import annotations

import pytest

from apps.shared.chart.object_keys import chart_artifact_object_key
from apps.shared.common.object_key_layout import (
    SCOPE_DOCUMENTS,
    SCOPE_MEDIA,
    tenant_scope_object_key,
    workspace_object_key,
)
from apps.shared.document.object_keys import document_object_key


def test_tenant_scope_object_key_documents():
    assert tenant_scope_object_key(
        tenant_id=9, scope=SCOPE_DOCUMENTS, relative_key="42/original/report.pdf"
    ) == document_object_key(tenant_id=9, relative_key="42/original/report.pdf")


def test_tenant_scope_object_key_media_matches_chart_helper():
    assert tenant_scope_object_key(
        tenant_id=9, scope=SCOPE_MEDIA, relative_key="charts/42/chart.svg"
    ) == chart_artifact_object_key(tenant_id=9, chart_id=42, filename="chart.svg")


def test_workspace_object_key():
    assert workspace_object_key(tenant_id=2, user_id=9, relative_key="decks/index.html") == (
        "tenants/t2/workspace/u9/decks/index.html"
    )


@pytest.mark.parametrize(
    ("kwargs", "match"),
    [
        ({"tenant_id": 0, "scope": SCOPE_DOCUMENTS, "relative_key": "a"}, "tenant_id"),
        ({"tenant_id": 1, "scope": "skills", "relative_key": "a"}, "unknown object store scope"),
        ({"tenant_id": 1, "scope": "workspace", "relative_key": "a"}, "workspace_object_key"),
    ],
)
def test_tenant_scope_object_key_validation(kwargs, match: str) -> None:
    with pytest.raises(ValueError, match=match):
        tenant_scope_object_key(**kwargs)