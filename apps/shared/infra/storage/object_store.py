"""Object storage port (bytes by logical key)."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import BinaryIO


@dataclass(frozen=True)
class ObjectMeta:
    size: int
    etag: str | None
    exists: bool


@dataclass(frozen=True)
class ListResult:
    keys: list[str]
    prefixes: list[str]
    truncated: bool


class ObjectStore(ABC):
    """Backend-agnostic object store (local disk, S3, etc.)."""

    @abstractmethod
    async def get_bytes(self, key: str) -> bytes:
        pass

    @abstractmethod
    async def put_bytes(self, key: str, data: bytes, *, content_type: str | None = None) -> None:
        pass

    @abstractmethod
    async def put_stream(self, key: str, stream: BinaryIO, *, content_type: str | None = None) -> None:
        pass

    @abstractmethod
    async def delete(self, key: str) -> bool:
        pass

    @abstractmethod
    async def head(self, key: str) -> ObjectMeta:
        pass

    @abstractmethod
    async def list_keys(
        self,
        prefix: str,
        *,
        max_keys: int,
        delimiter: str | None = None,
    ) -> ListResult:
        pass

    @abstractmethod
    async def presign_get(self, key: str, *, ttl_seconds: int = 3600) -> str | None:
        pass
