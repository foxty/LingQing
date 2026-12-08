"""Unit tests for document object keys."""

from __future__ import annotations

import pytest

from apps.config import get_tenant_documents_path
from apps.shared.document.object_keys import (
    document_object_key,
    document_object_key_from_storage_ref,
    resolve_document_object_key,
)


def test_document_object_key_happy_path():
    relative = "42/original/report.pdf"
    expected = document_object_key(tenant_id=9, relative_key=relative)
    assert resolve_document_object_key(9, relative) == expected


def test_resolve_document_object_key_from_relative_db_key():
    relative = "42/original/report.pdf"
    assert resolve_document_object_key(9, relative) == document_object_key(
        tenant_id=9, relative_key=relative
    )


def test_resolve_document_object_key_from_canonical_key():
    canonical = document_object_key(tenant_id=9, relative_key="42/original/report.pdf")
    assert resolve_document_object_key(9, canonical) == canonical


def test_resolve_document_object_key_tenant_mismatch():
    with pytest.raises(ValueError, match="does not match"):
        resolve_document_object_key(9, document_object_key(tenant_id=3, relative_key="x/y.pdf"))


def test_document_object_key_from_absolute_path():
    absolute = f"{get_tenant_documents_path(3)}/42/original/report.pdf"
    assert document_object_key_from_storage_ref(absolute) == document_object_key(
        tenant_id=3, relative_key="42/original/report.pdf"
    )


def test_document_object_key_from_canonical_without_tenant():
    canonical = document_object_key(tenant_id=3, relative_key="42/original/report.pdf")
    assert document_object_key_from_storage_ref(canonical) == canonical


def test_document_object_key_from_storage_ref_rejects_relative_without_tenant():
    with pytest.raises(ValueError, match="resolve_document_object_key"):
        document_object_key_from_storage_ref("42/original/report.pdf")