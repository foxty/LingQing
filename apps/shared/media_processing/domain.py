"""Kinds, modes, and errors for private chat media processing."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal, cast

from apps.shared.common.exceptions import InternalServiceError, ValidationError

MediaKind = Literal["image", "file", "audio"]


@dataclass(frozen=True)
class ChatMediaUploadLimits:
    """Ingress byte caps per attachment kind (values supplied from deployment config)."""

    image_bytes: int
    file_bytes: int
    audio_bytes: int


def upload_byte_limit(*, kind: MediaKind, limits: ChatMediaUploadLimits) -> int:
    return {"image": limits.image_bytes, "file": limits.file_bytes, "audio": limits.audio_bytes}[kind]


def coarse_ingress_byte_limit(limits: ChatMediaUploadLimits) -> int:
    """Upper bound for reading multipart bodies before the kind-specific check runs."""
    return max(limits.image_bytes, limits.file_bytes, limits.audio_bytes)


def ensure_upload_size(*, kind: MediaKind, size_bytes: int, limits: ChatMediaUploadLimits) -> None:
    limit = upload_byte_limit(kind=kind, limits=limits)
    if size_bytes <= 0 or size_bytes > limit:
        raise ValidationError(f"Attachment must be between 1 byte and {limit:,} bytes ({kind} limit).")


ProcessingMode = Literal["document", "describe", "ocr", "audio"]
ProcessingStatus = Literal["uploading", "pending", "completed", "failed"]

PROCESSING_MODE_DOCUMENT: ProcessingMode = "document"
PROCESSING_MODE_DESCRIBE: ProcessingMode = "describe"
PROCESSING_MODE_OCR: ProcessingMode = "ocr"
PROCESSING_MODE_AUDIO: ProcessingMode = "audio"

PROCESSING_STATUS_UPLOADING: ProcessingStatus = "uploading"
PROCESSING_STATUS_PENDING: ProcessingStatus = "pending"
PROCESSING_STATUS_COMPLETED: ProcessingStatus = "completed"
PROCESSING_STATUS_FAILED: ProcessingStatus = "failed"

_DEFAULT_MODE: dict[MediaKind, ProcessingMode] = {
    "image": PROCESSING_MODE_DESCRIBE,
    "file": PROCESSING_MODE_DOCUMENT,
    "audio": PROCESSING_MODE_AUDIO,
}
_ALLOWED_MODES: dict[MediaKind, frozenset[ProcessingMode]] = {
    "image": frozenset({"describe", "ocr"}),
    "file": frozenset({"document"}),
    "audio": frozenset({"audio"}),
}


class MediaProcessingError(InternalServiceError):
    """A provider was unavailable or failed to extract an uploaded original."""


def resolve_processing_mode(kind: str, mode: ProcessingMode | None) -> ProcessingMode:
    if kind not in _ALLOWED_MODES:
        raise ValidationError("Processing mode does not match the attachment type")
    media_kind = cast(MediaKind, kind)
    selected = mode or _DEFAULT_MODE[media_kind]
    if selected not in _ALLOWED_MODES[media_kind]:
        raise ValidationError("Processing mode does not match the attachment type")
    return selected
