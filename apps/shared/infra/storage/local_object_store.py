"""Local filesystem ``ObjectStore`` under ``DATA_ROOT`` keyed layout."""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import BinaryIO

from apps.config import get_tenant_documents_path, get_tenant_media_path
from apps.shared.common.data_paths import get_tenant_bash_workspace_dir
from apps.shared.infra.fs_text import resolve_path_under_root
from apps.shared.infra.logging import get_logger
from apps.shared.infra.storage.object_store import ListResult, ObjectMeta, ObjectStore

logger = get_logger(__name__)

# Key grammar: tenants/t{tenant_id}/{scope}/... (see per-context ``object_keys`` modules).
_KNOWN_KEY_SCOPES = frozenset({"documents", "media", "workspace"})


class ObjectNotFoundError(FileNotFoundError):
    """Raised when an object key does not resolve to an existing file."""


class LocalObjectStore(ObjectStore):
    def __init__(self, *, data_root: str) -> None:
        self._data_root = (data_root or "").strip()
        if not self._data_root:
            raise ValueError("data_root must be set for LocalObjectStore")

    def resolve_key_to_path(self, key: str) -> Path:
        """Map canonical object key to on-disk path (for tests and diagnostics)."""
        normalized = (key or "").strip().replace("\\", "/").strip("/")
        parts = [part for part in normalized.split("/") if part]
        if len(parts) < 3 or parts[0] != "tenants":
            raise ValueError(f"Invalid object key: {key}")

        tenant_token = parts[1]
        if not tenant_token.startswith("t") or not tenant_token[1:].isdigit():
            raise ValueError(f"Invalid tenant token in key: {key}")
        tenant_id = int(tenant_token[1:])
        scope_name = parts[2]

        if scope_name not in _KNOWN_KEY_SCOPES:
            raise ValueError(f"Unknown storage scope in key: {key}")

        if scope_name == "workspace":
            if len(parts) < 5 or not parts[3].startswith("u") or not parts[3][1:].isdigit():
                raise ValueError(f"Invalid workspace key (missing user): {key}")
            user_id = int(parts[3][1:])
            rel = "/".join(parts[4:])
            root = Path(get_tenant_bash_workspace_dir(self._data_root, tenant_id, user_id))
        elif scope_name == "media":
            rel = "/".join(parts[3:])
            root = Path(get_tenant_media_path(tenant_id))
        else:
            rel = "/".join(parts[3:])
            root = Path(get_tenant_documents_path(tenant_id))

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
            try:
                base_path = self.resolve_key_to_path(normalized_prefix)
            except ValueError:
                return ListResult(keys=[], prefixes=[], truncated=False)
            if not base_path.exists():
                return ListResult(keys=[], prefixes=[], truncated=False)
            scan_root = base_path if base_path.is_dir() else base_path.parent
        else:
            scan_root = Path(self._data_root) / "tenants"
            if not scan_root.is_dir():
                return ListResult(keys=[], prefixes=[], truncated=False)

        keys: list[str] = []
        prefixes: list[str] = []
        truncated = False

        if delimiter == "/":
            target = base_path if normalized_prefix and base_path.is_dir() else scan_root
            if not target.is_dir():
                return ListResult(keys=[], prefixes=[], truncated=False)
            for entry in sorted(target.iterdir(), key=lambda p: p.name.lower()):
                rel = self._path_to_key(entry)
                if rel is None:
                    continue
                if not rel.startswith(normalized_prefix):
                    continue
                if entry.is_dir():
                    prefixes.append(rel.rstrip("/") + "/")
                elif entry.is_file():
                    keys.append(rel)
                if len(keys) + len(prefixes) >= cap:
                    truncated = True
                    break
            return ListResult(keys=keys[:cap], prefixes=prefixes, truncated=truncated)

        pattern_root = scan_root.resolve()
        for path in sorted(pattern_root.rglob("*")):
            if not path.is_file():
                continue
            rel_key = self._path_to_key(path)
            if rel_key is None:
                continue
            if normalized_prefix and not rel_key.startswith(normalized_prefix):
                continue
            keys.append(rel_key)
            if len(keys) >= cap:
                truncated = True
                break

        return ListResult(keys=keys, prefixes=[], truncated=truncated)

    def _path_to_key(self, path: Path) -> str | None:
        """Best-effort: map resolved file path back to object key under DATA_ROOT."""
        data_root = Path(self._data_root).resolve()
        try:
            rel = path.resolve().relative_to(data_root)
        except ValueError:
            return None
        parts = rel.as_posix().split("/")
        if len(parts) < 4 or parts[0] != "tenants" or not parts[1].startswith("tenant_"):
            return None
        tenant_id = parts[1].replace("tenant_", "", 1)
        if not tenant_id.isdigit():
            return None
        segment = parts[2]
        if segment == "media":
            suffix = "/".join(parts[3:])
            return f"tenants/t{tenant_id}/media/{suffix}"
        if segment == "documents":
            suffix = "/".join(parts[3:])
            return f"tenants/t{tenant_id}/documents/{suffix}"
        if segment == "workspace" and len(parts) >= 5 and parts[3].startswith("user_"):
            user_id = parts[3].replace("user_", "", 1)
            suffix = "/".join(parts[4:])
            return f"tenants/t{tenant_id}/workspace/u{user_id}/{suffix}"
        return None

    async def presign_get(self, key: str, *, ttl_seconds: int = 3600) -> str | None:
        _ = key, ttl_seconds
        return None
