"""Domain rules for user memory kinds, hashing, and dedup."""

from __future__ import annotations

import hashlib
import re
import unicodedata
from enum import StrEnum

_WHITESPACE_RE = re.compile(r"\s+")


class MemoryKind(StrEnum):
    FACT = "fact"
    PREFERENCE = "preference"
    PLAYBOOK = "playbook"
    GUARDRAIL = "guardrail"
    ANTI_PATTERN = "anti_pattern"


class MemoryStatus(StrEnum):
    ACTIVE = "active"
    SUPERSEDED = "superseded"
    DELETED = "deleted"
    EVICTED = "evicted"


# Prompt selection and eviction ranking derived from kind (not stored per row).
PRIORITY_BY_KIND: dict[MemoryKind, float] = {
    MemoryKind.GUARDRAIL: 1.0,
    MemoryKind.ANTI_PATTERN: 0.95,
    MemoryKind.PREFERENCE: 0.7,
    MemoryKind.PLAYBOOK: 0.65,
    MemoryKind.FACT: 0.6,
}


def priority_for_kind(kind: MemoryKind | str) -> float:
    return PRIORITY_BY_KIND[kind if isinstance(kind, MemoryKind) else MemoryKind(kind)]


def normalize_memory_content(content: str) -> str:
    text = unicodedata.normalize("NFKC", content.strip().lower())
    text = _WHITESPACE_RE.sub(" ", text)
    return text.rstrip(".")


def content_hash(content: str) -> str:
    normalized = normalize_memory_content(content)
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()


def min_promotion_confidence(kind: MemoryKind) -> float:
    return 0.75 if kind == MemoryKind.FACT else 0.65
