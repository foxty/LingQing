"""Unit tests for user memory domain helpers."""

from apps.tenant_app_service.user_memory.domain import (
    MemoryKind,
    content_hash,
    normalize_memory_content,
)


def test_normalize_memory_content_collapses_case_and_whitespace():
    assert normalize_memory_content("  Hello   World.  ") == "hello world"


def test_content_hash_stable_for_normalized_duplicates():
    a = content_hash("Prefers USD")
    b = content_hash("prefers  usd")
    assert a == b


def test_memory_kind_values():
    assert MemoryKind.GUARDRAIL.value == "guardrail"
