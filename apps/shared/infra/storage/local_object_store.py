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
        if len(parts) < 3 or parts[0] != "tenants" or self._parse_tenant_token(parts, key) is None:
            raise ValueError(f"Invalid object key: {key}")
        if parts[2] not in _KNOWN_KEY_SCOPES:
            raise ValueError(f"Unknown storage scope in key: {key}")
        if parts[2] == "workspace" and len(parts) < 5:
            raise ValueError(f"Invalid workspace key (missing user): {key}")

        path = self._resolve_prefix_to_path(key, require_workspace_user=True)
        if path is None:
            raise ValueError(f"Invalid object key: {key}")
        return path

    def _parse_tenant_token(self, parts: list[str], raw: str) -> int | None:
        if len(parts) < 2 or parts[0] != "tenants":
            return None
        tenant_token = parts[1]
        if not tenant_token.startswith("t") or not tenant_token[1:].isdigit():
            return None
        return int(tenant_token[1:])

    def _resolve_prefix_to_path(self, raw: str, *, require_workspace_user: bool) -> Path | None:
        """Map a logical key or directory prefix to an on-disk path (no I/O, no mkdir)."""
        normalized = (raw or "").strip().replace("\\", "/").strip("/")
        if not normalized:
            return None

        parts = [part for part in normalized.split("/") if part]
        tenant_id = self._parse_tenant_token(parts, raw)
        if tenant_id is None:
            return None

        if len(parts) == 2:
            return Path(get_tenant_root_dir(self._data_root, tenant_id))

        scope_name = parts[2]
        if scope_name not in _KNOWN_KEY_SCOPES:
            return None

        if scope_name == "workspace":
            if len(parts) == 3:
                return Path(get_tenant_workspace_scope_dir(self._data_root, tenant_id))
            user_token = parts[3]
            if not user_token.startswith("u") or not user_token[1:].isdigit():
                return None
            if require_workspace_user and len(parts) < 5:
                raise ValueError(f"Invalid workspace key (missing user): {raw}")
            user_id = int(user_token[1:])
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
        try:
            return resolve_path_under_root(root, rel, root_label=scope_name)
        except ValueError:
            if require_workspace_user:
                raise
            return None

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
            base_path = self._resolve_prefix_to_path(normalized_prefix, require_workspace_user=False)
            if base_path is None:
                return ListResult(keys=[], prefixes=[], truncated=False)
            if not base_path.exists():
                return ListResult(keys=[], prefixes=[], truncated=False)
            scan_root = base_path if base_path.is_dir() else base_path.parent
        else:
            base_path = None
            scan_root = Path(self._data_root) / "tenants"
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

    def _fs_path_to_logical_key(self, path: Path) -> str | None:
        """Map resolved filesystem path under data_root to logical object key."""
        data_root = Path(self._data_root).resolve()
        try:
            rel = path.resolve().relative_to(data_root)
        except ValueError:
            return None
        parts = rel.as_posix().split("/")
        if len(parts) < 3 or parts[0] != "tenants" or not parts[1].startswith("tenant_"):
            return None
        tenant_id = parts[1].replace("tenant_", "", 1)
        if not tenant_id.isdigit():
            return None

        if len(parts) == 3:
            scope = parts[2]
            if scope in _KNOWN_KEY_SCOPES and path.is_dir():
                return f"tenants/t{tenant_id}/{scope}"
            return None

        segment = parts[2]
        if segment == "media":
            suffix = "/".join(parts[3:])
            return f"tenants/t{tenant_id}/media/{suffix}" if suffix else f"tenants/t{tenant_id}/media"
        if segment == "documents":
            suffix = "/".join(parts[3:])
            return (
                f"tenants/t{tenant_id}/documents/{suffix}" if suffix else f"tenants/t{tenant_id}/documents"
            )
        if segment == "workspace":
            if len(parts) >= 4 and parts[3].startswith("user_"):
                user_id = parts[3].replace("user_", "", 1)
                if not user_id.isdigit():
                    return None
                suffix = "/".join(parts[4:])
                if suffix:
                    return f"tenants/t{tenant_id}/workspace/u{user_id}/{suffix}"
                return f"tenants/t{tenant_id}/workspace/u{user_id}"
            if len(parts) == 3 and path.is_dir():
                return f"tenants/t{tenant_id}/workspace"
        return None

    async def presign_get(self, key: str, *, ttl_seconds: int = 3600) -> str | None:
        _ = key, ttl_seconds
        return None
