"""Thread-scoped operational playbook (structured agent guidance for one thread)."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from apps.shared.common.domain.base_domain_model import BaseDomainModel
from apps.shared.common.domain.memory import MemoryKind


@dataclass
class PlaybookEntry(BaseDomainModel):
    kind: MemoryKind
    content: str
    confidence: float = 0.0


@dataclass
class ThreadOperationalPlaybook(BaseDomainModel):
    """Snapshot of goals, constraints, and patterns for the current thread."""

    goals: list[str] = field(default_factory=list)
    verified: list[str] = field(default_factory=list)
    working_patterns: list[PlaybookEntry] = field(default_factory=list)
    anti_patterns: list[PlaybookEntry] = field(default_factory=list)
    constraints: list[PlaybookEntry] = field(default_factory=list)
    open_items: list[str] = field(default_factory=list)
    artifact_refs: list[str] = field(default_factory=list)

    def to_storage(self) -> dict[str, Any]:
        def dump_entry(item: PlaybookEntry) -> dict[str, Any]:
            return {
                "kind": item.kind.value,
                "content": item.content,
                "confidence": item.confidence,
            }

        return {
            "goals": list(self.goals),
            "verified": list(self.verified),
            "working_patterns": [dump_entry(item) for item in self.working_patterns],
            "anti_patterns": [dump_entry(item) for item in self.anti_patterns],
            "constraints": [dump_entry(item) for item in self.constraints],
            "open_items": list(self.open_items),
            "artifact_refs": list(self.artifact_refs),
        }

    @classmethod
    def from_storage(cls, raw: object) -> ThreadOperationalPlaybook | None:
        if not isinstance(raw, dict) or not raw:
            return None
        try:
            return cls(
                goals=_string_list(raw.get("goals")),
                verified=_string_list(raw.get("verified")),
                working_patterns=_parse_entries(raw.get("working_patterns")),
                anti_patterns=_parse_entries(raw.get("anti_patterns")),
                constraints=_parse_entries(raw.get("constraints")),
                open_items=_string_list(raw.get("open_items")),
                artifact_refs=_string_list(raw.get("artifact_refs")),
            )
        except (TypeError, ValueError):
            return None


def _string_list(value: object) -> list[str]:
    if not isinstance(value, list):
        return []
    return [str(item) for item in value if str(item).strip()]


def _parse_entries(value: object) -> list[PlaybookEntry]:
    if not isinstance(value, list):
        return []
    entries: list[PlaybookEntry] = []
    for item in value:
        if not isinstance(item, dict):
            continue
        kind_raw = item.get("kind")
        content = item.get("content")
        if not isinstance(kind_raw, str) or not isinstance(content, str) or not content.strip():
            continue
        try:
            kind = MemoryKind(kind_raw)
        except ValueError:
            continue
        confidence = item.get("confidence", 0.0)
        if not isinstance(confidence, (int, float)):
            confidence = 0.0
        entries.append(
            PlaybookEntry(
                kind=kind,
                content=content.strip(),
                confidence=float(confidence),
            )
        )
    return entries
