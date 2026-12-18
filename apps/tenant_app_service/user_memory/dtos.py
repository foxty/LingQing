"""Profile API contracts for per-user memory."""

from __future__ import annotations

from datetime import datetime
from typing import Annotated, Any

from pydantic import BaseModel, StringConstraints

from apps.shared.common.domain.memory import MemoryKind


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
