"""API and promotion contracts for per-user memory."""

from __future__ import annotations

from datetime import datetime
from typing import Annotated, Any

from pydantic import BaseModel, Field, StringConstraints

from apps.tenant_app_service.user_memory.domain import MemoryKind


class MemoryStructuredHints(BaseModel):
    domain: str | None = None
    tools: list[str] = Field(default_factory=list)
    entities: list[str] = Field(default_factory=list)


class UserMemoryCandidate(BaseModel):
    kind: MemoryKind
    content: str
    structured: MemoryStructuredHints | None = None
    confidence: float = Field(ge=0.0, le=1.0)
    promote: bool = True


class UserMemoryItemDTO(BaseModel):
    id: int
    kind: MemoryKind
    content: str
    structured: dict[str, Any] | None = None
    confidence: float
    status: str
    source: dict[str, Any] | None = None
    created_at: datetime
    updated_at: datetime


class UserMemoryListResponse(BaseModel):
    items: list[UserMemoryItemDTO]
    total: int


class UserMemoryUpdateRequest(BaseModel):
    content: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
