"""Application API for per-user workspace file operations."""

from __future__ import annotations

from pathlib import Path

from apps.config import EnvConfig
from apps.shared.common.exceptions import ValidationError
from apps.shared.infra.user_workspace import fs as workspace_fs
from apps.shared.infra.user_workspace.fs import user_workspace_write_lock
from apps.shared.user_workspace.blob_store import UserWorkspaceBlobStore
from apps.shared.user_workspace.domain import (
    ALLOWED_WORKSPACE_PREVIEW_SUFFIXES,
    ALLOWED_WORKSPACE_SERVE_SUFFIXES,
    ALLOWED_WORKSPACE_WRITE_SUFFIXES,
    DEFAULT_BINARY_WORKSPACE_WRITE_MAX_BYTES,
    DEFAULT_LIST_MAX_FILES,
    DEFAULT_READ_MAX_BYTES,
    DEFAULT_SERVE_MAX_BYTES,
    DEFAULT_WORKSPACE_DOWNLOAD_MAX_BYTES,
    DEFAULT_WRITE_LOCK_TIMEOUT_SECONDS,
    DEFAULT_WRITE_MAX_BYTES,
    is_reserved_workspace_path,
    normalize_workspace_path_prefix,
    normalize_workspace_relative_path,
)

_PATH_ERROR_CODE = "USER_WORKSPACE_INVALID_PATH"


def _resolve_relative_path(path: str, *, allow_reserved: bool = False) -> str:
    try:
        relative = normalize_workspace_relative_path(path)
    except ValueError as e:
        raise ValidationError(str(e), details={"code": _PATH_ERROR_CODE}) from e
    if not allow_reserved and is_reserved_workspace_path(relative):
        raise ValidationError(
            "Path is reserved for internal workspace cache.",
            details={"code": "USER_WORKSPACE_RESERVED_PATH"},
        )
    return relative


def _normalize_list_prefix(path_prefix: str) -> str:
    try:
        return normalize_workspace_path_prefix(path_prefix)
    except ValueError as e:
        raise ValidationError(str(e), details={"code": _PATH_ERROR_CODE}) from e


class UserWorkspaceService:
    """Tenant/user-scoped workspace (same tree as bash sandbox ``/workspace``).

    Bytes, list, and grep use ``UserWorkspaceBlobStore`` → ``ObjectStore`` and ``workspace_object_key``.
    Path validation and empty local directories still use the on-disk tree under ``data_root``.
    """

    def __init__(self, *, tenant_id: int, user_id: int, data_root: str) -> None:
        self.tenant_id = tenant_id
        self.user_id = user_id
        self.data_root = data_root

    @classmethod
    def for_actor(cls, *, tenant_id: int, user_id: int) -> UserWorkspaceService:
        return cls(tenant_id=tenant_id, user_id=user_id, data_root=EnvConfig.DATA_ROOT_PATH)

    @classmethod
    def for_owner(cls, *, tenant_id: int, owner_id: int) -> UserWorkspaceService:
        """Workspace tree for a resource owner (e.g. workspace-backed report assets)."""
        return cls.for_actor(tenant_id=tenant_id, user_id=owner_id)

    def list_files(
        self,
        *,
        path_prefix: str = "",
        name_glob: str | None = None,
        max_files: int = DEFAULT_LIST_MAX_FILES,
        immediate: bool = False,
    ) -> dict:
        prefix = _normalize_list_prefix(path_prefix)
        glob_pattern = (name_glob or "").strip() or None
        if immediate and glob_pattern is None:
            result = workspace_fs.list_workspace_directory_children(
                self.data_root,
                self.tenant_id,
                self.user_id,
                path_prefix=prefix,
                name_glob=None,
                max_entries=max_files,
                hide_dotfiles=True,
            )
            result["mode"] = "browse"
            return result
        result = workspace_fs.list_workspace_files(
            self.data_root,
            self.tenant_id,
            self.user_id,
            path_prefix=prefix,
            name_glob=name_glob,
            max_files=max_files,
        )
        result["mode"] = "search" if glob_pattern else "flat"
        return result

    def grep_files(
        self,
        pattern: str,
        *,
        case_insensitive: bool = False,
        max_matches: int = 100,
    ) -> dict:
        try:
            return workspace_fs.grep_workspace_files(
                self.data_root,
                self.tenant_id,
                self.user_id,
                pattern,
                allowed_suffixes=ALLOWED_WORKSPACE_WRITE_SUFFIXES,
                case_insensitive=case_insensitive,
                max_matches=max_matches,
            )
        except ValueError as e:
            raise ValidationError(
                str(e),
                details={"code": "USER_WORKSPACE_GREP_INVALID"},
            ) from e

    def read_file(self, path: str) -> str:
        relative_path = _resolve_relative_path(path)
        return workspace_fs.read_workspace_file(
            self.data_root,
            self.tenant_id,
            self.user_id,
            relative_path,
            max_bytes=DEFAULT_READ_MAX_BYTES,
            allowed_suffixes=ALLOWED_WORKSPACE_WRITE_SUFFIXES,
        )

    def read_file_bytes(self, path: str) -> bytes:
        relative_path = _resolve_relative_path(path)
        return workspace_fs.read_workspace_file_bytes(
            self.data_root,
            self.tenant_id,
            self.user_id,
            relative_path,
            max_bytes=DEFAULT_SERVE_MAX_BYTES,
            allowed_suffixes=ALLOWED_WORKSPACE_SERVE_SUFFIXES,
        )

    def read_preview_bytes(self, path: str) -> bytes:
        relative_path = _resolve_relative_path(path)
        return workspace_fs.read_workspace_file_bytes(
            self.data_root,
            self.tenant_id,
            self.user_id,
            relative_path,
            max_bytes=DEFAULT_SERVE_MAX_BYTES,
            allowed_suffixes=ALLOWED_WORKSPACE_PREVIEW_SUFFIXES,
        )

    def read_file_as_binary(self, path: str) -> bytes:
        """Read workspace file bytes for attachment download (owner-only routes)."""
        relative_path = _resolve_relative_path(path)
        return workspace_fs.read_workspace_file_bytes(
            self.data_root,
            self.tenant_id,
            self.user_id,
            relative_path,
            max_bytes=DEFAULT_WORKSPACE_DOWNLOAD_MAX_BYTES,
            allowed_suffixes=None,
        )

    def write_binary_file(
        self,
        path: str,
        data: bytes,
        *,
        max_bytes: int = DEFAULT_BINARY_WORKSPACE_WRITE_MAX_BYTES,
    ) -> dict[str, str | int]:
        """Write binary bytes to a workspace-relative path (suffix and size policy only)."""
        relative_path = _resolve_relative_path(path)
        suffix = Path(relative_path).suffix.lower()
        if suffix not in ALLOWED_WORKSPACE_WRITE_SUFFIXES:
            raise ValidationError(
                f"File suffix {suffix!r} is not allowed for workspace writes.",
                details={"code": "USER_WORKSPACE_INVALID_SUFFIX", "suffix": suffix},
            )
        if len(data) > max_bytes:
            raise ValidationError(
                f"Content exceeds max size ({max_bytes} bytes).",
                details={"path": relative_path, "size": len(data)},
            )
        store = UserWorkspaceBlobStore.for_user(
            tenant_id=self.tenant_id,
            user_id=self.user_id,
            data_root=self.data_root,
        )
        with user_workspace_write_lock(self.tenant_id, self.user_id):
            store.write_bytes(relative_path, data)
        return {"path": relative_path, "byte_length": len(data), "sandbox_path": f"/workspace/{relative_path}"}

    def write_file(self, path: str, content: str) -> dict[str, str]:
        relative_path = _resolve_relative_path(path)
        return workspace_fs.write_workspace_file(
            self.data_root,
            self.tenant_id,
            self.user_id,
            relative_path,
            content,
            max_bytes=DEFAULT_WRITE_MAX_BYTES,
            allowed_suffixes=ALLOWED_WORKSPACE_WRITE_SUFFIXES,
            lock_timeout_seconds=DEFAULT_WRITE_LOCK_TIMEOUT_SECONDS,
        )

    def patch_file(self, path: str, old_text: str, new_text: str) -> dict[str, str]:
        relative_path = _resolve_relative_path(path)
        return workspace_fs.patch_workspace_file(
            self.data_root,
            self.tenant_id,
            self.user_id,
            relative_path,
            old_text,
            new_text,
            max_bytes=DEFAULT_WRITE_MAX_BYTES,
            allowed_suffixes=ALLOWED_WORKSPACE_WRITE_SUFFIXES,
            lock_timeout_seconds=DEFAULT_WRITE_LOCK_TIMEOUT_SECONDS,
        )
