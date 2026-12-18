"""Structured response contracts for rollup memory extraction."""

from typing import Annotated, Literal, TypedDict

from pydantic import BaseModel, Field, OnErrorOmit, field_validator

from apps.shared.common.domain.memory import MemoryEvidenceScope, MemoryKind

TargetId = Annotated[int, Field(strict=True, gt=0)]


class MemoryPromptItem(TypedDict):
    id: int
    kind: MemoryKind
    content: str
    protected: bool


class _MemoryChange(BaseModel, extra="forbid"):
    evidence_turn: int = Field(
        ge=1, strict=True, description="1-based turn where the user established, confirmed or retracted this memory"
    )
    evidence_scope: MemoryEvidenceScope
    confidence: float = Field(ge=0.0, le=1.0)


class _MemoryWithContent(_MemoryChange):
    kind: MemoryKind
    content: str


class AddMemoryExtraction(_MemoryWithContent):
    action: Literal["add"]


class SupersedeMemoryExtraction(_MemoryWithContent):
    action: Literal["supersede"]
    target_id: TargetId


class InvalidateMemoryExtraction(_MemoryChange):
    action: Literal["invalidate"]
    target_id: TargetId


class ReinforceMemoryExtraction(_MemoryChange):
    action: Literal["reinforce"]
    target_id: TargetId


# Keep nested anyOf for providers that don't support discriminated oneOf.
MemoryChangeExtraction = (
    AddMemoryExtraction | SupersedeMemoryExtraction | InvalidateMemoryExtraction | ReinforceMemoryExtraction
)


class PlaybookEntryExtraction(BaseModel):
    kind: MemoryKind
    content: str
    confidence: float = Field(ge=0.0, le=1.0)


class ThreadOperationalPlaybookExtraction(BaseModel):
    narrative: str = ""
    goals: list[str] = Field(default_factory=list)
    verified: list[str] = Field(default_factory=list)
    working_patterns: list[PlaybookEntryExtraction] = Field(default_factory=list)
    anti_patterns: list[PlaybookEntryExtraction] = Field(default_factory=list)
    constraints: list[PlaybookEntryExtraction] = Field(default_factory=list)
    open_items: list[str] = Field(default_factory=list)
    artifact_refs: list[str] = Field(default_factory=list)

    def has_content(self) -> bool:
        """True when compacting this payload would keep narrative or a list item."""
        if self.narrative.strip():
            return True
        if any(item.strip() for item in (*self.goals, *self.verified, *self.open_items, *self.artifact_refs)):
            return True
        return any(
            item.content.strip()
            for items in (self.working_patterns, self.anti_patterns, self.constraints)
            for item in items
        )


class MemoryExtractionResult(BaseModel):
    """Rollup extractor: thread playbook snapshot + proposed user memory changes."""

    thread: ThreadOperationalPlaybookExtraction
    user_memory_changes: list[OnErrorOmit[MemoryChangeExtraction]] = Field(default_factory=list)

    @field_validator("user_memory_changes", mode="before")
    @classmethod
    def ignore_malformed_change_list(cls, value: object) -> list:
        return value if isinstance(value, list) else []
