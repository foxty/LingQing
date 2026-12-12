"""``FileStorage`` implementation backed by ``ObjectStore`` (local adapter today)."""

from __future__ import annotations

from typing import BinaryIO

from apps.shared.document.object_keys import document_object_key, document_object_key_from_storage_ref
from apps.shared.infra.logging import get_logger
from apps.shared.infra.storage.base import FileStorage
from apps.shared.infra.storage.factory import get_object_store
from apps.shared.infra.storage.local_object_store import LocalObjectStore, ObjectNotFoundError
from apps.shared.infra.storage.object_store import ObjectStore
from apps.shared.infra.storage.s3_object_store import S3ObjectStore

logger = get_logger(__name__)


class ObjectStoreFileStorage(FileStorage):
    """Persist document layout keys through ``ObjectStore`` (same on-disk tree as ``LocalFileStorage``).

    ``read`` / ``delete`` / ``exists`` accept canonical document object keys
    (``tenants/t*/documents/...``) or legacy absolute paths; callers should pass keys from
    ``resolve_document_object_key``.
    """

    def __init__(self, store: ObjectStore | None = None) -> None:
        self._store = store or get_object_store()

    async def save(self, tenant_id: str, filename: str, file_content: BinaryIO) -> str:
        key = document_object_key(tenant_id=int(tenant_id), relative_key=filename)
        logger.info("Saving file via ObjectStore key=%s", key)
        await self._store.put_stream(key, file_content)
        return filename.replace("\\", "/")

    async def read(self, file_url: str) -> bytes:
        key = document_object_key_from_storage_ref(file_url)
        try:
            return await self._store.get_bytes(key)
        except (ObjectNotFoundError, FileNotFoundError) as exc:
            raise FileNotFoundError(f"File not found: {file_url}") from exc

    async def delete(self, file_url: str) -> bool:
        key = document_object_key_from_storage_ref(file_url)
        deleted = await self._store.delete(key)
        if deleted:
            logger.info("File deleted via ObjectStore key=%s", key)
        else:
            logger.warning("File not found for deletion: %s", file_url)
        return deleted

    async def exists(self, file_url: str) -> bool:
        key = document_object_key_from_storage_ref(file_url)
        meta = await self._store.head(key)
        return meta.exists

    async def get_size(self, file_url: str) -> int:
        key = document_object_key_from_storage_ref(file_url)
        meta = await self._store.head(key)
        if not meta.exists:
            raise FileNotFoundError(f"File not found: {file_url}")
        return meta.size

    async def generate_presigned_url(self, file_url: str, expiration: int = 3600) -> str | None:
        key = document_object_key_from_storage_ref(file_url)
        return await self._store.presign_get(key, ttl_seconds=expiration)

    async def get_local_path(self, file_url: str) -> str:
        key = document_object_key_from_storage_ref(file_url)
        if isinstance(self._store, LocalObjectStore):
            path = self._store.resolve_key_to_path(key)
            if not path.is_file():
                raise FileNotFoundError(f"File not found: {file_url}")
            return str(path)
        if isinstance(self._store, S3ObjectStore):
            return await self._store.materialize_local_copy(key)
        raise NotImplementedError("get_local_path requires LocalObjectStore or S3ObjectStore")

    def resolve_key_for_diagnostics(self, file_url: str) -> str:
        """Expose canonical object key (tests and diagnostics)."""
        return document_object_key_from_storage_ref(file_url)
