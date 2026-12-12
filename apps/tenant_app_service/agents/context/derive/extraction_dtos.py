"""Structured response contract for the MemoryExtractor mini-agent."""

from typing import Literal

from pydantic import BaseModel, Field

from apps.tenant_app_service.user_memory.dtos import UserMemoryCandidate


class PlaybookAssertionExtraction(BaseModel):
    kind: Literal["fact", "preference", "playbook", "guardrail", "anti_pattern"]
    content: str
    confidence: float = Field(ge=0.0, le=1.0)


class ThreadOperationalPlaybookExtraction(BaseModel):
    goals: list[str] = Field(default_factory=list)
    verified: list[str] = Field(default_factory=list)
    working_patterns: list[PlaybookAssertionExtraction] = Field(default_factory=list)
    anti_patterns: list[PlaybookAssertionExtraction] = Field(default_factory=list)
    constraints: list[PlaybookAssertionExtraction] = Field(default_factory=list)
    open_items: list[str] = Field(default_factory=list)
    artifact_refs: list[str] = Field(default_factory=list)


class MemoryExtractionResult(BaseModel):
    thread: ThreadOperationalPlaybookExtraction
    user_candidates: list[UserMemoryCandidate] = Field(default_factory=list)
