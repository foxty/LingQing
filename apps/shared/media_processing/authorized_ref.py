"""Opaque scope for processing after application-layer authorization."""

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class AuthorizedMediaRef:
    """Tenant/thread/media triple granted by chat or agent authorization."""

    tenant_id: int
    thread_id: str
    media_id: str
