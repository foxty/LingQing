"""Per-user workspace bytes and enumeration via ``ObjectStore`` (canonical workspace object keys)."""

from __future__ import annotations

import fnmatch
from pathlib import Path
from typing import Any

from apps.shared.common.object_key_layout import workspace_key_for_user
from apps.shared.common.path_scope import MAX_LIST_MAX_FILES
from apps.shared.infra.fs_text import (
    DEFAULT_GREP_MAX_FILE_BYTES,
    DEFAULT_GREP_MAX_MATCHES,
    grep_utf8_text_in_relative_files,
)
from apps.shared.infra.storage.async_blocking import run_object_store_coroutine
from apps.shared.infra.storage.factory import get_object_store
from apps.shared.infra.storage.local_object_store import LocalObjectStore, ObjectNotFoundError
from apps.shared.infra.storage.object_store import ObjectMeta, ObjectStore
from apps.shared.infra.storage.s3_object_store import S3ObjectStore
from apps.shared.user_workspace.domain import (
    WORKSPACE_ENUM_SCAN_MAX_KEYS,
    is_reserved_workspace_path,
    relative_path_matches_glob,
)
from apps.shared.user_workspace.object_keys import workspace_object_key


class UserWorkspaceBlobStore:
    """Tenant/user-scoped workspace I/O through ``ObjectStore`` (local or S3)."""

    def __init__(self, *, tenant_id: int, user_id: int, store: ObjectStore) -> None:
        if tenant_id < 1:
            raise ValueError("tenant_id must be positive")
        if user_id < 1:
            raise ValueError("user_id must be positive")
        self._tenant_id = tenant_id
        self._user_id = user_id
        self._store = store

    @classmethod
    def for_user(
        cls,
        *,
        tenant_id: int,
        user_id: int,
        data_root: str | None = None,
    ) -> UserWorkspaceBlobStore:
        """Build a store scoped to one user workspace.

        When ``data_root`` is set (tests / explicit host root), use a local object store on that
        root. Otherwise use the process-wide factory (local or S3 per ``FILE_STORAGE_TYPE``).
        """
        if data_root is not None and data_root.strip():
            store: ObjectStore = LocalObjectStore(data_root=data_root.strip())
        else:
            store = get_object_store()
        return cls(tenant_id=tenant_id, user_id=user_id, store=store)

    def object_key(self, relative_path: str) -> str:
        return workspace_object_key(
            tenant_id=self._tenant_id,
            user_id=self._user_id,
            relative_key=relative_path,
        )

    def _logical_prefix(self, path_prefix: str) -> str:
        return workspace_key_for_user(self._tenant_id, self._user_id, suffix=(path_prefix or "").strip("/"))

    def relative_path_from_object_key(self, key: str) -> str | None:
        base = workspace_key_for_user(self._tenant_id, self._user_id)
        norm = (key or "").strip().replace("\\", "/").strip("/")
        if norm == base:
            return ""
        lead = f"{base}/"
        if not norm.startswith(lead):
            return None
        return norm[len(lead) :]

    def _list_object_keys(self, logical_prefix: str, *, max_keys: int, delimiter: str | None) -> list[str]:
        result = run_object_store_coroutine(
            self._store.list_keys(logical_prefix, max_keys=max_keys, delimiter=delimiter)
        )
        return list(result.keys)

    def _enumerate_object_keys(self, logical_prefix: str) -> tuple[list[str], bool]:
        """Collect object keys for search/grep (scan budget before glob / API cap)."""
        if isinstance(self._store, (LocalObjectStore, S3ObjectStore)):
            return self._store.list_all_keys_sync(
                logical_prefix,
                max_total=WORKSPACE_ENUM_SCAN_MAX_KEYS,
            )
        keys = self._list_object_keys(
            logical_prefix,
            max_keys=WORKSPACE_ENUM_SCAN_MAX_KEYS,
            delimiter=None,
        )
        return keys, len(keys) >= WORKSPACE_ENUM_SCAN_MAX_KEYS

    @staticmethod
    def _immediate_child_name(*, parent_prefix: str, child_relative: str) -> str | None:
        parent = (parent_prefix or "").strip("/")
        child = (child_relative or "").strip("/")
        if not child:
            return None
        if parent:
            if child == parent:
                return None
            if not child.startswith(f"{parent}/"):
                return None
            remainder = child[len(parent) + 1 :]
        else:
            remainder = child
        if not remainder or "/" in remainder:
            return None
        return remainder

    def list_relative_files(
        self,
        *,
        path_prefix: str = "",
        name_glob: str | None = None,
        max_files: int,
    ) -> dict[str, Any]:
        """Recursive flat file listing (workspace-relative paths), same shape as ``list_scoped_relative_files``."""
        prefix = (path_prefix or "").strip("/")
        glob_pattern = (name_glob or "").strip() or None
        cap = min(max(1, int(max_files)), MAX_LIST_MAX_FILES)
        logical_prefix = self._logical_prefix(prefix)

        keys, scan_truncated = self._enumerate_object_keys(logical_prefix)
        matched: list[str] = []

        for key in keys:
            rel = self.relative_path_from_object_key(key)
            if rel is None or not rel:
                continue
            if prefix and not (rel == prefix or rel.startswith(f"{prefix}/")):
                continue
            if glob_pattern is not None and not relative_path_matches_glob(rel, glob_pattern):
                continue
            if is_reserved_workspace_path(rel):
                continue
            matched.append(rel)

        matched.sort()
        list_truncated = len(matched) > cap
        return {
            "files": matched[:cap],
            "path_prefix": prefix,
            "name_glob": glob_pattern,
            "truncated": list_truncated or scan_truncated,
            "total_matched": len(matched),
        }

    def list_directory_children(
        self,
        *,
        path_prefix: str = "",
        name_glob: str | None = None,
        max_entries: int,
        hide_dotfiles: bool = True,
    ) -> dict[str, Any]:
        """One-level browse listing using ``list_keys`` delimiter (S3/local parity)."""
        prefix = (path_prefix or "").strip("/")
        glob_pattern = (name_glob or "").strip() or None
        cap = max(1, int(max_entries))
        logical_prefix = self._logical_prefix(prefix)

        listed = run_object_store_coroutine(self._store.list_keys(logical_prefix, max_keys=cap, delimiter="/"))

        folders: list[str] = []
        files: list[str] = []
        seen_folders: set[str] = set()
        seen_files: set[str] = set()

        for raw_prefix in listed.prefixes:
            rel = self.relative_path_from_object_key(raw_prefix.rstrip("/"))
            if rel is None:
                continue
            name = self._immediate_child_name(parent_prefix=prefix, child_relative=rel)
            if not name or (hide_dotfiles and name.startswith(".")):
                continue
            if glob_pattern is not None and not fnmatch.fnmatch(name, glob_pattern):
                continue
            if name not in seen_folders:
                seen_folders.add(name)
                folders.append(name)

        for key in listed.keys:
            rel = self.relative_path_from_object_key(key)
            if rel is None:
                continue
            name = self._immediate_child_name(parent_prefix=prefix, child_relative=rel)
            if not name or (hide_dotfiles and name.startswith(".")):
                continue
            if glob_pattern is not None and not fnmatch.fnmatch(name, glob_pattern):
                continue
            if name not in seen_files:
                seen_files.add(name)
                files.append(name)

        folders.sort(key=str.lower)
        files.sort(key=str.lower)
        truncated = listed.truncated or len(folders) + len(files) >= cap

        return {
            "folders": folders,
            "files": files,
            "path_prefix": prefix,
            "name_glob": glob_pattern,
            "truncated": truncated,
        }

    def grep_files(
        self,
        pattern: str,
        *,
        allowed_suffixes: frozenset[str],
        case_insensitive: bool = False,
        max_matches: int = DEFAULT_GREP_MAX_MATCHES,
        max_file_bytes: int = DEFAULT_GREP_MAX_FILE_BYTES,
    ) -> dict[str, Any]:
        """Search UTF-8 file contents under the user workspace prefix."""
        logical_prefix = self._logical_prefix("")
        keys, scan_truncated = self._enumerate_object_keys(logical_prefix)
        relative_paths = []
        for key in keys:
            rel = self.relative_path_from_object_key(key)
            if rel and not is_reserved_workspace_path(rel):
                relative_paths.append(rel)

        def _read_text(rel: str) -> str | None:
            if allowed_suffixes is not None and Path(rel).suffix.lower() not in allowed_suffixes:
                return None
            meta = self.head(rel)
            if not meta.exists or meta.size > max_file_bytes:
                return None
            try:
                return self.read_bytes(rel).decode("utf-8")
            except (ObjectNotFoundError, OSError, UnicodeDecodeError):
                return None

        result = grep_utf8_text_in_relative_files(
            relative_paths,
            pattern,
            read_text=_read_text,
            allowed_suffixes=None,
            case_insensitive=case_insensitive,
            max_matches=max_matches,
        )
        if scan_truncated:
            result = {**result, "truncated": True}
        return result

    def head(self, relative_path: str) -> ObjectMeta:
        return run_object_store_coroutine(self._store.head(self.object_key(relative_path)))

    def read_bytes(self, relative_path: str) -> bytes:
        try:
            return run_object_store_coroutine(self._store.get_bytes(self.object_key(relative_path)))
        except (ObjectNotFoundError, FileNotFoundError) as exc:
            raise ObjectNotFoundError(str(exc)) from exc

    def write_bytes(
        self,
        relative_path: str,
        data: bytes,
        *,
        content_type: str | None = None,
    ) -> None:
        run_object_store_coroutine(
            self._store.put_bytes(self.object_key(relative_path), data, content_type=content_type)
        )

    def delete(self, relative_path: str) -> bool:
        return run_object_store_coroutine(self._store.delete(self.object_key(relative_path)))
