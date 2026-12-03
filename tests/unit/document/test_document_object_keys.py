"""Unit tests for document object keys."""

from __future__ import annotations

import pytest

from apps.config import get_tenant_documents_path
from apps.shared.document.object_keys import document_object_key, document_object_key_from_storage_ref


def test_document_object_key_happy_path():
    assert document_object_key(tenant_id=9, relative_key="42/original/report.pdf") == (
        "tenants/t9/documents/42/original/report.pdf"
    )


def test_document_object_key_from_absolute_path():
    absolute = f"{get_tenant_documents_path(3)}/42/original/report.pdf"
    assert document_object_key_from_storage_ref(absolute) == "tenants/t3/documents/42/original/report.pdf"


@pytest.mark.parametrize(
    ("ref", "message"),
    [
        ("s3://bucket/9/report.pdf", "s3://"),
        ("42/original/report.pdf", "resolve_storage_ref"),
    ],
)
def test_document_object_key_from_storage_ref_rejects_ambiguous(ref: str, message: str):
    with pytest.raises(ValueError, match=message):
        document_object_key_from_storage_ref(ref)