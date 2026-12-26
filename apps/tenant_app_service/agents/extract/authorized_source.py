"""Authorized byte sources for agent extraction tools."""

from __future__ import annotations

import hashlib

from apps.shared.media_processing.domain import MediaKind


class AuthorizedFileSource:
    """Bytes source granted by agent-layer authorization."""

    __slots__ = (
        "file_ref",
        "filename",
        "mime_type",
        "kind",
        "sha256",
        "tenant_id",
        "thread_id",
        "media_id",
        "pinned_message_id",
        "_read_bytes",
    )

    def __init__(
        self,
        *,
        file_ref: str,
        filename: str,
        mime_type: str,
        kind: MediaKind,
        sha256: str,
        tenant_id: int,
        read_bytes,
        thread_id: str | None = None,
        media_id: str | None = None,
        pinned_message_id: str | None = None,
    ) -> None:
        self.file_ref = file_ref
        self.filename = filename
        self.mime_type = mime_type
        self.kind = kind
        self.sha256 = sha256.lower()
        self.tenant_id = tenant_id
        self.thread_id = thread_id
        self.media_id = media_id
        self.pinned_message_id = pinned_message_id
        self._read_bytes = read_bytes

    async def read_original_bytes(self) -> bytes:
        return await self._read_bytes()


def sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()
