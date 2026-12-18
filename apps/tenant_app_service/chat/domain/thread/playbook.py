"""Thread-scoped operational playbook (structured agent guidance for one thread)."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from apps.shared.common.domain.base_domain_model import BaseDomainModel
from apps.shared.common.domain.memory import MemoryKind

PLAYBOOK_SCHEMA_VERSION = 2
NARRATIVE_MAX_CHARS = 800
GOALS_MAX = 5
VERIFIED_MAX = 8
VERIFIED_ITEM_CHARS = 120
OPEN_ITEMS_MAX = 10
OPEN_ITEM_CHARS = 200
ARTIFACT_REFS_MAX = 8
ARTIFACT_ITEM_CHARS = 100
PLAYBOOK_ENTRY_LIST_MAX = 6
PLAYBOOK_ENTRY_ITEM_CHARS = 200


def clip_text(text: str, max_chars: int) -> str:
    cleaned = text.strip()
    if len(cleaned) <= max_chars:
        return cleaned
    if max_chars <= 3:
        return cleaned[:max_chars]
    return cleaned[: max_chars - 3].rstrip() + "..."


@dataclass
class PlaybookEntry(BaseDomainModel):
    kind: MemoryKind
    content: str
    confidence: float = 0.0


@dataclass
class ThreadOperationalPlaybook(BaseDomainModel):
    """Snapshot of goals, constraints, and patterns for the current thread."""

    narrative: str = ""
    schema_version: int = PLAYBOOK_SCHEMA_VERSION
    goals: list[str] = field(default_factory=list)
    verified: list[str] = field(default_factory=list)
    working_patterns: list[PlaybookEntry] = field(default_factory=list)
    anti_patterns: list[PlaybookEntry] = field(default_factory=list)
    constraints: list[PlaybookEntry] = field(default_factory=list)
    open_items: list[str] = field(default_factory=list)
    artifact_refs: list[str] = field(default_factory=list)

    def compact(self) -> ThreadOperationalPlaybook:
        """Return a capped copy suitable for persistence and prompt rendering."""
        return ThreadOperationalPlaybook(
            narrative=clip_text(self.narrative, NARRATIVE_MAX_CHARS),
            schema_version=PLAYBOOK_SCHEMA_VERSION,
            goals=_clip_string_list(self.goals, GOALS_MAX, OPEN_ITEM_CHARS),
            verified=_clip_string_list(self.verified, VERIFIED_MAX, VERIFIED_ITEM_CHARS),
            working_patterns=_clip_entries(self.working_patterns, PLAYBOOK_ENTRY_LIST_MAX, PLAYBOOK_ENTRY_ITEM_CHARS),
            anti_patterns=_clip_entries(self.anti_patterns, PLAYBOOK_ENTRY_LIST_MAX, PLAYBOOK_ENTRY_ITEM_CHARS),
            constraints=_clip_entries(self.constraints, PLAYBOOK_ENTRY_LIST_MAX, PLAYBOOK_ENTRY_ITEM_CHARS),
            open_items=_clip_string_list(self.open_items, OPEN_ITEMS_MAX, OPEN_ITEM_CHARS),
            artifact_refs=_clip_string_list(self.artifact_refs, ARTIFACT_REFS_MAX, ARTIFACT_ITEM_CHARS),
        )

    def has_content(self) -> bool:
        if self.narrative.strip():
            return True
        if any(
            (
                self.goals,
                self.verified,
                self.working_patterns,
                self.anti_patterns,
                self.constraints,
                self.open_items,
                self.artifact_refs,
            )
        ):
            return True
        return False

    def to_storage(self) -> dict[str, Any]:
        def dump_entry(item: PlaybookEntry) -> dict[str, Any]:
            return {
                "kind": item.kind.value,
                "content": item.content,
                "confidence": item.confidence,
            }

        return {
            "schema_version": self.schema_version,
            "narrative": self.narrative,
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
            narrative = raw.get("narrative")
            schema_version = raw.get("schema_version", PLAYBOOK_SCHEMA_VERSION)
            if not isinstance(narrative, str):
                narrative = ""
            if not isinstance(schema_version, int):
                schema_version = PLAYBOOK_SCHEMA_VERSION
            return cls(
                narrative=narrative,
                schema_version=schema_version,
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


def _clip_string_list(items: list[str], max_items: int, max_chars: int) -> list[str]:
    clipped: list[str] = []
    for item in items:
        text = clip_text(str(item), max_chars)
        if text:
            clipped.append(text)
        if len(clipped) >= max_items:
            break
    return clipped


def _clip_entries(items: list[PlaybookEntry], max_items: int, max_chars: int) -> list[PlaybookEntry]:
    clipped: list[PlaybookEntry] = []
    for item in items:
        content = clip_text(item.content, max_chars)
        if not content:
            continue
        clipped.append(PlaybookEntry(kind=item.kind, content=content, confidence=item.confidence))
        if len(clipped) >= max_items:
            break
    return clipped
