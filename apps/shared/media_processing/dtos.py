"""Result shapes for on-demand chat media extraction."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict

from apps.shared.media_processing.domain import ProcessingMode


class ProcessedMediaArtifact(BaseModel):
    model_config = ConfigDict(frozen=True)

    mode: ProcessingMode
    filename: str
    mime_type: str
    text: str | None = None
    description: str | None = None
    transcript: str | None = None
    duration_sec: float | None = None
    truncated: bool = False
