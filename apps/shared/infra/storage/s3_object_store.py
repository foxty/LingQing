"""S3-compatible ``ObjectStore`` using the same keyed layout as local disk."""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import BinaryIO

from apps.shared.infra.logging import get_logger
from apps.shared.infra.storage.local_object_store import LocalObjectStore, ObjectNotFoundError
from apps.shared.infra.storage.object_store import ListResult, ObjectMeta, ObjectStore

logger = get_logger(__name__)


def _build_s3_client(
    *,
    region: str,
    endpoint_url: str | None,
    access_key_id: str | None,
    secret_access_key: str | None,
    use_ssl: bool,
):
    try:
        import boto3
    except ImportError as exc:
        raise ImportError("boto3 is required for S3 ObjectStore. Install with: pip install boto3") from exc

    client_kwargs: dict = {
        "region_name": region,
        "use_ssl": use_ssl,
    }
    if endpoint_url:
        client_kwargs["endpoint_url"] = endpoint_url
    if access_key_id and secret_access_key:
        client_kwargs["aws_access_key_id"] = access_key_id
        client_kwargs["aws_secret_access_key"] = secret_access_key
    return boto3.client("s3", **client_kwargs)


class S3ObjectStore(ObjectStore):
    """Store object bytes in S3 using paths aligned with ``DATA_ROOT`` layout."""

    def __init__(
        self,
        *,
        bucket: str,
        data_root: str,
        region: str = "us-west-2",
        prefix: str = "",
        endpoint_url: str | None = None,
        access_key_id: str | None = None,
        secret_access_key: str | None = None,
        use_ssl: bool = True,
    ) -> None:
        if not bucket:
            raise ValueError("bucket must be set for S3ObjectStore")
        if not data_root:
            raise ValueError("data_root must be set for S3ObjectStore key resolution")

        self._bucket = bucket
        self._data_root = Path(data_root).resolve()
        self._prefix = prefix.strip("/")
        self._local_resolver = LocalObjectStore(data_root=data_root)
        self._s3 = _build_s3_client(
            region=region,
            endpoint_url=endpoint_url,
            access_key_id=access_key_id,
            secret_access_key=secret_access_key,
            use_ssl=use_ssl,
        )
        provider = "AWS S3" if not endpoint_url else f"S3-compatible ({endpoint_url})"
        logger.info("S3ObjectStore initialized: provider=%s, bucket=%s", provider, bucket)

    def object_key_to_s3_key(self, key: str) -> str:
        """Map canonical object key to S3 object key (for tests)."""
        path = self._local_resolver.resolve_key_to_path(key)
        rel = path.resolve().relative_to(self._data_root).as_posix()
        if self._prefix:
            return f"{self._prefix}/{rel}"
        return rel

    async def get_bytes(self, key: str) -> bytes:
        return await asyncio.to_thread(self._get_bytes_sync, key)

    def _get_bytes_sync(self, key: str) -> bytes:
        from botocore.exceptions import ClientError

        s3_key = self.object_key_to_s3_key(key)
        try:
            response = self._s3.get_object(Bucket=self._bucket, Key=s3_key)
        except ClientError as exc:
            error_code = exc.response.get("Error", {}).get("Code")
            if error_code in ("NoSuchKey", "404", "NotFound"):
                raise ObjectNotFoundError(f"Object not found: {key}") from exc
            raise
        return response["Body"].read()

    async def put_bytes(self, key: str, data: bytes, *, content_type: str | None = None) -> None:
        await asyncio.to_thread(self._put_bytes_sync, key, data, content_type)

    def _put_bytes_sync(self, key: str, data: bytes, content_type: str | None) -> None:
        s3_key = self.object_key_to_s3_key(key)
        extra: dict = {}
        if content_type:
            extra["ContentType"] = content_type
        self._s3.put_object(Bucket=self._bucket, Key=s3_key, Body=data, **extra)

    async def put_stream(self, key: str, stream: BinaryIO, *, content_type: str | None = None) -> None:
        payload = await asyncio.to_thread(stream.read)
        await self.put_bytes(key, payload, content_type=content_type)

    async def delete(self, key: str) -> bool:
        return await asyncio.to_thread(self._delete_sync, key)

    def _delete_sync(self, key: str) -> bool:
        s3_key = self.object_key_to_s3_key(key)
        try:
            self._s3.head_object(Bucket=self._bucket, Key=s3_key)
        except Exception:
            return False
        self._s3.delete_object(Bucket=self._bucket, Key=s3_key)
        return True

    async def head(self, key: str) -> ObjectMeta:
        return await asyncio.to_thread(self._head_sync, key)

    def _head_sync(self, key: str) -> ObjectMeta:
        s3_key = self.object_key_to_s3_key(key)
        try:
            response = self._s3.head_object(Bucket=self._bucket, Key=s3_key)
        except Exception:
            return ObjectMeta(size=0, etag=None, exists=False)
        etag = response.get("ETag")
        if isinstance(etag, str):
            etag = etag.strip('"')
        return ObjectMeta(size=int(response["ContentLength"]), etag=etag, exists=True)

    async def list_keys(
        self,
        prefix: str,
        *,
        max_keys: int,
        delimiter: str | None = None,
    ) -> ListResult:
        return await asyncio.to_thread(self._list_keys_sync, prefix, max_keys, delimiter)

    def _list_keys_sync(
        self,
        prefix: str,
        max_keys: int,
        delimiter: str | None,
    ) -> ListResult:
        cap = max(1, int(max_keys))
        normalized = (prefix or "").strip().replace("\\", "/").strip("/")
        if normalized:
            try:
                path = self._local_resolver.resolve_key_to_path(normalized)
                rel_prefix = path.resolve().relative_to(self._data_root).as_posix()
            except ValueError:
                return ListResult(keys=[], prefixes=[], truncated=False)
            s3_prefix = f"{self._prefix}/{rel_prefix}" if self._prefix else rel_prefix
            if not s3_prefix.endswith("/") and path.is_dir():
                s3_prefix += "/"
        else:
            s3_prefix = f"{self._prefix}/" if self._prefix else ""

        params: dict = {
            "Bucket": self._bucket,
            "Prefix": s3_prefix,
            "MaxKeys": cap,
        }
        if delimiter:
            params["Delimiter"] = delimiter

        response = self._s3.list_objects_v2(**params)
        contents = response.get("Contents") or []
        common_prefixes = response.get("CommonPrefixes") or []

        keys: list[str] = []
        for item in contents:
            key = item.get("Key")
            if not key or key.endswith("/"):
                continue
            keys.append(self._s3_key_to_object_key(key))
            if len(keys) >= cap:
                break

        prefixes = [self._s3_key_to_object_key(cp.get("Prefix", "")) for cp in common_prefixes if cp.get("Prefix")]
        truncated = bool(response.get("IsTruncated")) or len(keys) >= cap
        return ListResult(keys=keys[:cap], prefixes=prefixes, truncated=truncated)

    def _s3_key_to_object_key(self, s3_key: str) -> str:
        rel = s3_key
        if self._prefix and rel.startswith(f"{self._prefix}/"):
            rel = rel[len(self._prefix) + 1 :]
        path = (self._data_root / rel).resolve()
        canonical = self._local_resolver._path_to_key(path)
        return canonical if canonical else rel

    async def presign_get(self, key: str, *, ttl_seconds: int = 3600) -> str | None:
        return await asyncio.to_thread(self._presign_get_sync, key, ttl_seconds)

    def _presign_get_sync(self, key: str, ttl_seconds: int) -> str | None:
        s3_key = self.object_key_to_s3_key(key)
        try:
            return self._s3.generate_presigned_url(
                "get_object",
                Params={"Bucket": self._bucket, "Key": s3_key},
                ExpiresIn=max(1, int(ttl_seconds)),
            )
        except Exception as exc:
            logger.error("Failed to presign S3 object %s: %s", s3_key, exc)
            return None