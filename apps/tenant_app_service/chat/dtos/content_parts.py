"""Transport shapes for authored content and server-resolved history parts."""

from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, TypeAdapter, ValidationError

MAX_CONTENT_PARTS = 32


class _InputPart(BaseModel):
    model_config = ConfigDict(extra="forbid")


class TextPart(_InputPart):
    type: Literal["text"]
    text: str = Field(max_length=100_000)


class MediaPartInput(_InputPart):
    type: Literal["image", "file", "audio"]
    media_id: UUID


class ArtifactPartInput(_InputPart):
    type: Literal["artifact"]
    artifact_id: int = Field(gt=0)


ContentPartInput = Annotated[TextPart | MediaPartInput | ArtifactPartInput, Field(discriminator="type")]


class MediaPart(BaseModel):
    type: Literal["image", "file", "audio"]
    media_id: UUID | None = None  # absent only for a failed channel import
    filename: str
    mime_type: str
    status: Literal["ready", "failed", "unavailable"] = "ready"
    transcript: str | None = None


class ArtifactPart(BaseModel):
    type: Literal["artifact"] = "artifact"
    artifact_id: int
    artifact_type: str
    title: str
    resource_id: int | None = None
    inaccessible: bool = False


ContentPart = Annotated[TextPart | MediaPart | ArtifactPart, Field(discriminator="type")]

# Workbench parts plus channel ingress may already supply resolved ``MediaPart``.
IngressPart = ContentPartInput | MediaPart

_PARTS = TypeAdapter(list[ContentPart])


def stored_content_parts(metadata: dict | None) -> list[ContentPart] | None:
    """Keep legacy and malformed/unrecognized historical rows readable."""
    parts = (metadata or {}).get("content_parts")
    if not parts:
        return None
    try:
        return _PARTS.validate_python(parts)
    except ValidationError:
        return None
