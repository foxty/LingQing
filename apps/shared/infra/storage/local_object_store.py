"""Local filesystem ``ObjectStore`` under ``DATA_ROOT`` keyed layout."""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import BinaryIO

from apps.shared.common.data_paths import (
    get_tenant_bash_workspace_dir,
    get_tenant_documents_dir,
    get_tenant_media_dir,
    get_tenant_root_dir,
    get_tenant_workspace_scope_dir,
)
from apps.shared.common.object_key_layout import (
    DISK_TENANT_DIR_PREFIX,
    DISK_USER_DIR_PREFIX,
    MIN_KEY_SEGMENTS,
    OBJECT_STORE_SCOPES,
    TENANTS_SEGMENT,
    parse_tenant_id_from_token,
    parse_user_id_from_token,
    tenant_key_segment,
    user_key_segment,
)
from apps.shared.infra.fs_text import resolve_path_under_root
from apps.shared.infra.logging import get_logger
from apps.shared.infra.storage.object_store import ListResult, ObjectMeta, ObjectStore

logger = get_logger(__name__)


class ObjectNotFoundError(FileNotFoundError):
    """Raised when an object key does not resolve to an existing file."""


class LocalObjectStore(ObjectStore):
    def __init__(self, *, data_root: str) -> None:
        self._data_root = (data_root or "").strip()
        if not self._data_root:
            raise ValueError("data_root must be set for LocalObjectStore")

    def resolve_key_to_path(self, key: str) -> Path:
        """Map a logical object key or list prefix to an on-disk path (no I/O, no mkdir).

        Directory-level prefixes (``tenants/t1/workspace``, ``.../u5``) resolve to
        their scope directories; ``get_bytes`` / ``head`` still require a file key.
        """
        path = self._resolve_prefix_to_path(key)
        if path is None:
            raise ValueError(f"Invalid object key: {key}")
        return path

    def _parse_tenant_token(self, parts: list[str]) -> int | None:
        if len(parts) < 2 or parts[0] != TENANTS_SEGMENT:
            return None
        return parse_tenant_id_from_token(parts[1])

    def _resolve_prefix_to_path(self, raw: str) -> Path | None:
        """Map a logical key or directory prefix to an on-disk path (no I/O, no mkdir)."""
        normalized = (raw or "").strip().replace("\\", "/").strip("/")
        if not normalized:
            return None

        parts = [part for part in normalized.split("/") if part]
        tenant_id = self._parse_tenant_token(parts)
        if tenant_id is None:
            return None

        if len(parts) == 2:
            return Path(get_tenant_root_dir(self._data_root, tenant_id))

        scope_name = parts[2]
        if scope_name not in OBJECT_STORE_SCOPES:
            return None

        if scope_name == "workspace":
            if len(parts) == MIN_KEY_SEGMENTS:
                return Path(get_tenant_workspace_scope_dir(self._data_root, tenant_id))
            user_token = parts[3]
            user_id = parse_user_id_from_token(user_token)
            if user_id is None:
                return None
            root = Path(get_tenant_bash_workspace_dir(self._data_root, tenant_id, user_id))
            rel = "/".join(parts[4:])
        elif scope_name == "media":
            root = Path(get_tenant_media_dir(self._data_root, tenant_id))
            rel = "/".join(parts[3:])
        else:
            root = Path(get_tenant_documents_dir(self._data_root, tenant_id))
            rel = "/".join(parts[3:])

        if not rel:
            return root
        return resolve_path_under_root(root, rel, root_label=scope_name)

    async def get_bytes(self, key: str) -> bytes:
        return await asyncio.to_thread(self._get_bytes_sync, key)

    def _get_bytes_sync(self, key: str) -> bytes:
        path = self.resolve_key_to_path(key)
        if not path.is_file():
            raise ObjectNotFoundError(f"Object not found: {key}")
        return path.read_bytes()

    async def put_bytes(self, key: str, data: bytes, *, content_type: str | None = None) -> None:
        _ = content_type
        await asyncio.to_thread(self._put_bytes_sync, key, data)

    def _put_bytes_sync(self, key: str, data: bytes) -> None:
        path = self.resolve_key_to_path(key)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)

    async def put_stream(self, key: str, stream: BinaryIO, *, content_type: str | None = None) -> None:
        payload = await asyncio.to_thread(stream.read)
        await self.put_bytes(key, payload, content_type=content_type)

    async def delete(self, key: str) -> bool:
        return await asyncio.to_thread(self._delete_sync, key)

    def _delete_sync(self, key: str) -> bool:
        path = self.resolve_key_to_path(key)
        if not path.is_file():
            return False
        path.unlink()
        return True

    async def head(self, key: str) -> ObjectMeta:
        return await asyncio.to_thread(self._head_sync, key)

    def _head_sync(self, key: str) -> ObjectMeta:
        path = self.resolve_key_to_path(key)
        if not path.is_file():
            return ObjectMeta(size=0, etag=None, exists=False)
        stat = path.stat()
        return ObjectMeta(size=stat.st_size, etag=None, exists=True)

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
        normalized_prefix = (prefix or "").strip().replace("\\", "/").strip("/")

        if normalized_prefix:
            base_path = self._resolve_prefix_to_path(normalized_prefix)
            if base_path is None:
                return ListResult(keys=[], prefixes=[], truncated=False)
            if not base_path.exists():
                return ListResult(keys=[], prefixes=[], truncated=False)
            scan_root = base_path if base_path.is_dir() else base_path.parent
        else:
            base_path = None
            scan_root = Path(self._data_root) / TENANTS_SEGMENT
            if not scan_root.is_dir():
                return ListResult(keys=[], prefixes=[], truncated=False)

        keys: list[str] = []
        prefixes: list[str] = []
        truncated = False

        if delimiter == "/":
            target = scan_root
            if normalized_prefix and base_path is not None and base_path.is_dir():
                target = base_path
            if not target.is_dir():
                return ListResult(keys=[], prefixes=[], truncated=False)
            for entry in sorted(target.iterdir(), key=lambda p: p.name.lower()):
                logical = self._fs_path_to_logical_key(entry)
                if logical is None:
                    continue
                prefix_key = logical.rstrip("/")
                if normalized_prefix and not (
                    prefix_key == normalized_prefix or prefix_key.startswith(f"{normalized_prefix}/")
                ):
                    continue
                if entry.is_dir():
                    prefixes.append(prefix_key + "/")
                elif entry.is_file():
                    keys.append(logical)
                if len(keys) + len(prefixes) >= cap:
                    truncated = True
                    break
            return ListResult(keys=keys[:cap], prefixes=prefixes, truncated=truncated)

        pattern_root = scan_root.resolve()
        for path in sorted(pattern_root.rglob("*")):
            if not path.is_file():
                continue
            rel_key = self._fs_path_to_logical_key(path)
            if rel_key is None:
                continue
            if normalized_prefix and not rel_key.startswith(normalized_prefix):
                continue
            keys.append(rel_key)
            if len(keys) >= cap:
                truncated = True
                break

        return ListResult(keys=keys, prefixes=[], truncated=truncated)

    def list_all_keys_sync(self, prefix: str, *, max_total: int) -> tuple[list[str], bool]:
        """List up to ``max_total`` object keys under ``prefix`` (recursive, no delimiter)."""
        result = self._list_keys_sync(prefix, max_keys=max(1, int(max_total)), delimiter=None)
        return result.keys, result.truncated

    def _fs_path_to_logical_key(self, path: Path) -> str | None:
        """Map a path under ``data_root`` back to a logical key for ``list_keys``.

        ``list_keys`` walks the filesystem; this inverts ``_resolve_prefix_to_path``
        so delimiter listings and recursive scans emit the same key strings that
        ``get_bytes`` / ``put_bytes`` use.
        """
        data_root = Path(self._data_root).resolve()
        try:
            rel = path.resolve().relative_to(data_root)
        except ValueError:
            return None
        parts = rel.as_posix().split("/")
        if len(parts) < MIN_KEY_SEGMENTS or parts[0] != TENANTS_SEGMENT:
            return None
        if not parts[1].startswith(DISK_TENANT_DIR_PREFIX):
            return None
        tenant_id = parts[1][len(DISK_TENANT_DIR_PREFIX) :]
        if not tenant_id.isdigit():
            return None

        t_key = tenant_key_segment(int(tenant_id))

        if len(parts) == MIN_KEY_SEGMENTS:
            scope = parts[2]
            if scope in OBJECT_STORE_SCOPES and path.is_dir():
                return f"{TENANTS_SEGMENT}/{t_key}/{scope}"
            return None

        segment = parts[2]
        if segment == "media":
            suffix = "/".join(parts[3:])
            return f"{TENANTS_SEGMENT}/{t_key}/media/{suffix}" if suffix else f"{TENANTS_SEGMENT}/{t_key}/media"
        if segment == "documents":
            suffix = "/".join(parts[3:])
            head = f"{TENANTS_SEGMENT}/{t_key}/documents"
            return f"{head}/{suffix}" if suffix else head
        if segment == "workspace" and len(parts) >= 4 and parts[3].startswith(DISK_USER_DIR_PREFIX):
            user_id = parts[3][len(DISK_USER_DIR_PREFIX) :]
            if not user_id.isdigit():
                return None
            u_key = user_key_segment(int(user_id))
            suffix = "/".join(parts[4:])
            head = f"{TENANTS_SEGMENT}/{t_key}/workspace/{u_key}"
            return f"{head}/{suffix}" if suffix else head
        return None

    async def presign_get(self, key: str, *, ttl_seconds: int = 3600) -> str | None:
        _ = key, ttl_seconds
        return None
