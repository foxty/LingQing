"""Thread-scoped media references loaded by chat for agent tools."""

from dataclasses import dataclass
from uuid import UUID

from apps.shared.media_processing.domain import MediaKind


@dataclass(frozen=True)
class TriggerMediaReference:
    media_id: UUID
    kind: MediaKind
