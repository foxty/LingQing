"""Memory vocabulary shared by thread playbooks, extraction and user memory."""

from datetime import timedelta
from enum import StrEnum


class MemoryKind(StrEnum):
    FACT = "fact"
    PREFERENCE = "preference"
    PLAYBOOK = "playbook"
    GUARDRAIL = "guardrail"
    ANTI_PATTERN = "anti_pattern"


class MemoryEvidenceScope(StrEnum):
    EXPLICIT_DURABLE = "explicit_durable"
    INFERRED_DURABLE = "inferred_durable"
    TEMPORARY = "temporary"
    UNCLEAR = "unclear"


class MemoryStatus(StrEnum):
    ACTIVE = "active"
    SUPERSEDED = "superseded"
    INVALIDATED = "invalidated"
    DELETED = "deleted"
    EVICTED = "evicted"


EVICTED_MEMORY_RETENTION = timedelta(days=30)
