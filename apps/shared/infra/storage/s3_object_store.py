"""S3-backed ``ObjectStore`` for canonical tenant object keys."""

from __future__ import annotations

import asyncio
import tempfile
from pathlib import Path
from typing import Any, BinaryIO

from apps.config import EnvConfig
from apps.shared.infra.logging import get_logger
from apps.shared.infra.storage.local_object_store import ObjectNotFoundError
from apps.shared.infra.storage.object_store import ListResult, ObjectMeta, ObjectStore
from apps.shared.infra.storage.s3_client import create_s3_client

logger = get_logger(__name__)


class S3ObjectStore(ObjectStore):
    """Maps logical object keys to one S3 bucket (optional global key prefix)."""

    def __init__(
        self,
        *,
        bucket: str,
        s3_client: Any,
        key_prefix: str = "",
    ) -> None:
        self._bucket = (bucket or "").strip()
        if not self._bucket:
            raise ValueError("bucket must be set for S3ObjectStore")
        self._client = s3_client
        self._key_prefix = (key_prefix or "").strip().strip("/")

    @classmethod
    def from_env(cls) -> S3ObjectStore:
        if not EnvConfig.S3_BUCKET:
            raise ValueError("S3_BUCKET is required when FILE_STORAGE_TYPE=s3")
        client = create_s3_client(
            region=EnvConfig.S3_REGION,
            endpoint_url=EnvConfig.S3_ENDPOINT_URL or None,
            access_key_id=EnvConfig.OBJECT_STORAGE_ACCESS_KEY or None,
            secret_access_key=EnvConfig.OBJECT_STORAGE_SECRET_KEY or None,
            use_ssl=EnvConfig.S3_USE_SSL,
        )
        provider = "AWS S3" if not EnvConfig.S3_ENDPOINT_URL else f"S3-compatible ({EnvConfig.S3_ENDPOINT_URL})"
        logger.info(
            "S3ObjectStore initialized: provider=%s bucket=%s region=%s prefix=%r",
            provider,
            EnvConfig.S3_BUCKET,
            EnvConfig.S3_REGION,
            EnvConfig.S3_PREFIX,
        )
        return cls(bucket=EnvConfig.S3_BUCKET, s3_client=client, key_prefix=EnvConfig.S3_PREFIX)

    def bucket_key(self, logical_key: str) -> str:
        normalized = (logical_key or "").strip().replace("\\", "/").strip("/")
        if not normalized:
            raise ValueError("logical object key must be non-empty")
        if self._key_prefix:
            return f"{self._key_prefix}/{normalized}"
        return normalized

    async def get_bytes(self, key: str) -> bytes:
        return await asyncio.to_thread(self._get_bytes_sync, key)

    def _get_bytes_sync(self, key: str) -> bytes:
        object_key = self.bucket_key(key)
        try:
            response = self._client.get_object(Bucket=self._bucket, Key=object_key)
        except Exception as exc:
            if _is_not_found(exc):
                raise ObjectNotFoundError(f"Object not found: {key}") from exc
            raise
        return response["Body"].read()

    async def put_bytes(self, key: str, data: bytes, *, content_type: str | None = None) -> None:
        await asyncio.to_thread(self._put_bytes_sync, key, data, content_type)

    def _put_bytes_sync(self, key: str, data: bytes, content_type: str | None) -> None:
        object_key = self.bucket_key(key)
        extra: dict[str, Any] = {"ServerSideEncryption": "AES256"}
        if content_type:
            extra["ContentType"] = content_type
        self._client.put_object(Bucket=self._bucket, Key=object_key, Body=data, **extra)

    async def put_stream(self, key: str, stream: BinaryIO, *, content_type: str | None = None) -> None:
        payload = await asyncio.to_thread(stream.read)
        await self.put_bytes(key, payload, content_type=content_type)

    async def delete(self, key: str) -> bool:
        return await asyncio.to_thread(self._delete_sync, key)

    def _delete_sync(self, key: str) -> bool:
        object_key = self.bucket_key(key)
        try:
            self._client.head_object(Bucket=self._bucket, Key=object_key)
        except Exception as exc:
            if _is_not_found(exc):
                return False
            raise
        self._client.delete_object(Bucket=self._bucket, Key=object_key)
        return True

    async def head(self, key: str) -> ObjectMeta:
        return await asyncio.to_thread(self._head_sync, key)

    def _head_sync(self, key: str) -> ObjectMeta:
        object_key = self.bucket_key(key)
        try:
            response = self._client.head_object(Bucket=self._bucket, Key=object_key)
        except Exception as exc:
            if _is_not_found(exc):
                return ObjectMeta(size=0, etag=None, exists=False)
            raise
        etag = response.get("ETag")
        if isinstance(etag, str):
            etag = etag.strip('"')
        return ObjectMeta(
            size=int(response.get("ContentLength") or 0),
            etag=etag,
            exists=True,
        )

    async def list_keys(
        self,
        prefix: str,
        *,
        max_keys: int,
        delimiter: str | None = None,
    ) -> ListResult:
        return await asyncio.to_thread(
            self._list_keys_sync,
            prefix,
            max_keys=max_keys,
            delimiter=delimiter,
        )

    def _list_keys_sync(
        self,
        prefix: str,
        *,
        max_keys: int,
        delimiter: str | None,
    ) -> ListResult:
        cap = max(1, int(max_keys))
        logical_prefix = (prefix or "").strip().replace("\\", "/").strip("/")
        s3_prefix = self.bucket_key(logical_prefix) if logical_prefix else self._key_prefix
        if s3_prefix and not s3_prefix.endswith("/") and delimiter == "/":
            s3_prefix = f"{s3_prefix}/"

        keys: list[str] = []
        prefixes: list[str] = []
        truncated = False
        kwargs: dict[str, Any] = {
            "Bucket": self._bucket,
            "Prefix": s3_prefix or "",
            "MaxKeys": cap,
        }
        if delimiter:
            kwargs["Delimiter"] = delimiter

        response = self._client.list_objects_v2(**kwargs)
        prefix_strip = f"{self._key_prefix}/" if self._key_prefix else ""

        for entry in response.get("CommonPrefixes") or []:
            raw = str(entry.get("Prefix") or "")
            logical = _logical_key_from_bucket_key(raw, prefix_strip)
            if logical:
                prefixes.append(logical.rstrip("/") + "/")

        for entry in response.get("Contents") or []:
            raw = str(entry.get("Key") or "")
            if raw.endswith("/"):
                continue
            logical = _logical_key_from_bucket_key(raw, prefix_strip)
            if logical:
                keys.append(logical)
            if len(keys) >= cap:
                truncated = True
                break

        if response.get("IsTruncated"):
            truncated = True

        return ListResult(keys=keys[:cap], prefixes=prefixes, truncated=truncated)

    def list_all_keys_sync(self, prefix: str, *, max_total: int) -> tuple[list[str], bool]:
        """Paginate ``ListObjectsV2`` until ``max_total`` keys or prefix exhausted."""
        cap = max(1, int(max_total))
        logical_prefix = (prefix or "").strip().replace("\\", "/").strip("/")
        s3_prefix = self.bucket_key(logical_prefix) if logical_prefix else self._key_prefix
        prefix_strip = f"{self._key_prefix}/" if self._key_prefix else ""

        keys: list[str] = []
        truncated = False
        token: str | None = None
        response: dict[str, Any] = {}

        while len(keys) < cap:
            batch = min(1000, cap - len(keys))
            kwargs: dict[str, Any] = {
                "Bucket": self._bucket,
                "Prefix": s3_prefix or "",
                "MaxKeys": batch,
            }
            if token:
                kwargs["ContinuationToken"] = token
            response = self._client.list_objects_v2(**kwargs)
            for entry in response.get("Contents") or []:
                raw = str(entry.get("Key") or "")
                if raw.endswith("/"):
                    continue
                logical = _logical_key_from_bucket_key(raw, prefix_strip)
                if logical:
                    keys.append(logical)
                if len(keys) >= cap:
                    truncated = True
                    break
            if truncated:
                break
            if not response.get("IsTruncated"):
                break
            token = response.get("NextContinuationToken")
            if not token:
                break

        if not truncated and response.get("IsTruncated"):
            truncated = True

        return keys, truncated

    async def presign_get(self, key: str, *, ttl_seconds: int = 3600) -> str | None:
        return await asyncio.to_thread(self._presign_get_sync, key, ttl_seconds)

    def _presign_get_sync(self, key: str, ttl_seconds: int) -> str | None:
        object_key = self.bucket_key(key)
        try:
            return self._client.generate_presigned_url(
                "get_object",
                Params={"Bucket": self._bucket, "Key": object_key},
                ExpiresIn=max(1, int(ttl_seconds)),
            )
        except Exception as exc:
            logger.warning("S3 presign failed for key=%s: %s", key, exc)
            return None

    async def materialize_local_copy(self, key: str) -> str:
        """Download object bytes to a temp file (for parsers that need a local path)."""
        data = await self.get_bytes(key)
        suffix = Path(self.bucket_key(key)).suffix
        temp_file = tempfile.NamedTemporaryFile(delete=False, suffix=suffix or ".bin")
        try:
            temp_file.write(data)
        finally:
            temp_file.close()
        return temp_file.name


def _logical_key_from_bucket_key(bucket_key: str, prefix_strip: str) -> str | None:
    cleaned = (bucket_key or "").strip().strip("/")
    if prefix_strip and cleaned.startswith(prefix_strip):
        cleaned = cleaned[len(prefix_strip) :]
    elif prefix_strip and cleaned == prefix_strip.strip("/"):
        return ""
    return cleaned or None


def _is_not_found(exc: Exception) -> bool:
    response = getattr(exc, "response", None)
    if isinstance(response, dict):
        code = (response.get("Error") or {}).get("Code")
        if code in {"404", "NoSuchKey", "NotFound", "NoSuchBucket"}:
            return True
    return False
