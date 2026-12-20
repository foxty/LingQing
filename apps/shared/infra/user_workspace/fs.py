"""List, read, and grep files in a user's persistent workspace directory.

I/O only: callers supply path normalization, suffix allowlists, and size caps.
"""

from __future__ import annotations

import threading
from contextlib import contextmanager
from pathlib import Path
from typing import Any

from apps.shared.common.data_paths import get_tenant_bash_workspace_dir
from apps.shared.common.exceptions import ValidationError
from apps.shared.infra.fs_text import (
    DEFAULT_GREP_MAX_FILE_BYTES,
    DEFAULT_GREP_MAX_MATCHES,
    resolve_path_under_root,
)
from apps.shared.infra.storage.local_object_store import ObjectNotFoundError
from apps.shared.user_workspace.blob_store import UserWorkspaceBlobStore

# In-process write serialization per (tenant_id, user_id), not per file. User workspace is
# agent-facing: one turn at a time per thread is the common case, so concurrent writes to the
# same path are very unlikely. A coarse lock keeps patch read-modify-write simple (see live-app
# per-app lock). threading.Lock does not coordinate across API workers; if multiple processes
# share one DATA_ROOT, add OS flock or Postgres advisory locks at the application/tool layer.
_USER_WORKSPACE_LOCKS: dict[tuple[int, int], threading.Lock] = {}
_USER_WORKSPACE_LOCK_GUARD = threading.Lock()

_DEFAULT_WRITE_LOCK_TIMEOUT_SECONDS = 2.0


@contextmanager
def user_workspace_write_lock(
    tenant_id: int,
    user_id: int,
    *,
    timeout_seconds: float = _DEFAULT_WRITE_LOCK_TIMEOUT_SECONDS,
):
    key = (tenant_id, user_id)
    with _USER_WORKSPACE_LOCK_GUARD:
        if key not in _USER_WORKSPACE_LOCKS:
            _USER_WORKSPACE_LOCKS[key] = threading.Lock()
        lock = _USER_WORKSPACE_LOCKS[key]
    acquired = lock.acquire(timeout=timeout_seconds)
    if not acquired:
        raise ValidationError(
            "Could not acquire user workspace write lock.",
            details={"code": "USER_WORKSPACE_WRITE_LOCK_TIMEOUT"},
        )
    try:
        yield
    finally:
        lock.release()


def _validate_suffix(
    file_path: Path,
    *,
    relative_path: str,
    allowed_suffixes: frozenset[str],
    purpose: str,
) -> None:
    suffix = file_path.suffix.lower()
    if suffix not in allowed_suffixes:
        raise ValidationError(
            f"File suffix '{suffix or '(none)'}' is not allowed for {purpose}.",
            details={"path": relative_path},
        )


def workspace_root(data_root: str, tenant_id: int, user_id: int, *, create: bool = False) -> Path:
    path = Path(get_tenant_bash_workspace_dir(data_root, tenant_id, user_id))
    if create:
        path.mkdir(parents=True, exist_ok=True)
    return path


def _resolve_relative(root: Path, relative_path: str) -> Path:
    return resolve_path_under_root(root, relative_path, root_label="user workspace")


def _workspace_blob_store(data_root: str, tenant_id: int, user_id: int) -> UserWorkspaceBlobStore:
    return UserWorkspaceBlobStore.for_user(tenant_id=tenant_id, user_id=user_id, data_root=data_root)


def list_workspace_directory_children(
    data_root: str,
    tenant_id: int,
    user_id: int,
    *,
    path_prefix: str = "",
    name_glob: str | None = None,
    max_entries: int,
    hide_dotfiles: bool = True,
) -> dict[str, Any]:
    """List immediate child folders and files (OS-style one level). ``path_prefix`` is normalized."""
    prefix = (path_prefix or "").strip("/")
    if prefix:
        root = workspace_root(data_root, tenant_id, user_id, create=False)
        target = _resolve_relative(root, prefix)
        if target.exists() and not target.is_dir():
            raise ValidationError("Directory not found.", details={"path": path_prefix or "/"})

    result = _workspace_blob_store(data_root, tenant_id, user_id).list_directory_children(
        path_prefix=prefix,
        name_glob=name_glob,
        max_entries=max_entries,
        hide_dotfiles=hide_dotfiles,
    )
    return result


def list_workspace_files(
    data_root: str,
    tenant_id: int,
    user_id: int,
    *,
    path_prefix: str = "",
    name_glob: str | None = None,
    max_files: int,
) -> dict[str, Any]:
    """List workspace paths. ``path_prefix`` must already be normalized by the application layer."""
    prefix = (path_prefix or "").strip("/")
    root = workspace_root(data_root, tenant_id, user_id, create=True)
    if prefix:
        _resolve_relative(root, prefix)
    return _workspace_blob_store(data_root, tenant_id, user_id).list_relative_files(
        path_prefix=prefix,
        name_glob=name_glob,
        max_files=max_files,
    )


def grep_workspace_files(
    data_root: str,
    tenant_id: int,
    user_id: int,
    pattern: str,
    *,
    allowed_suffixes: frozenset[str],
    case_insensitive: bool = False,
    max_matches: int = DEFAULT_GREP_MAX_MATCHES,
    max_file_bytes: int = DEFAULT_GREP_MAX_FILE_BYTES,
) -> dict:
    workspace_root(data_root, tenant_id, user_id, create=True)
    return _workspace_blob_store(data_root, tenant_id, user_id).grep_files(
        pattern,
        allowed_suffixes=allowed_suffixes,
        case_insensitive=case_insensitive,
        max_matches=max_matches,
        max_file_bytes=max_file_bytes,
    )


def read_workspace_file_bytes(
    data_root: str,
    tenant_id: int,
    user_id: int,
    relative_path: str,
    *,
    max_bytes: int,
    allowed_suffixes: frozenset[str] | None,
) -> bytes:
    root = workspace_root(data_root, tenant_id, user_id, create=False)
    file_path = _resolve_relative(root, relative_path)
    if allowed_suffixes is not None:
        _validate_suffix(
            file_path,
            relative_path=relative_path,
            allowed_suffixes=allowed_suffixes,
            purpose="HTTP serve",
        )
    store = _workspace_blob_store(data_root, tenant_id, user_id)
    meta = store.head(relative_path)
    if not meta.exists:
        raise ValidationError("File not found or unreadable.", details={"path": relative_path})
    if meta.size > max_bytes:
        raise ValidationError(
            f"File exceeds max size ({max_bytes} bytes).",
            details={"path": relative_path, "size": meta.size},
        )
    try:
        return store.read_bytes(relative_path)
    except ObjectNotFoundError as e:
        raise ValidationError("File not found or unreadable.", details={"path": relative_path}) from e
    except OSError as e:
        raise ValidationError("Failed to read file.", details={"path": relative_path}) from e


def read_workspace_file(
    data_root: str,
    tenant_id: int,
    user_id: int,
    relative_path: str,
    *,
    max_bytes: int,
    allowed_suffixes: frozenset[str],
) -> str:
    payload = read_workspace_file_bytes(
        data_root,
        tenant_id,
        user_id,
        relative_path,
        max_bytes=max_bytes,
        allowed_suffixes=allowed_suffixes,
    )
    try:
        return payload.decode("utf-8")
    except UnicodeDecodeError as e:
        raise ValidationError("Failed to read file.", details={"path": relative_path}) from e


def _write_workspace_file_unlocked(
    data_root: str,
    tenant_id: int,
    user_id: int,
    relative_path: str,
    content: str,
    *,
    max_bytes: int,
    allowed_suffixes: frozenset[str],
) -> None:
    encoded_len = len(content.encode("utf-8"))
    if encoded_len > max_bytes:
        raise ValidationError(
            f"Content exceeds max size ({max_bytes} bytes).",
            details={"path": relative_path, "size": encoded_len},
        )
    root = workspace_root(data_root, tenant_id, user_id, create=True)
    file_path = _resolve_relative(root, relative_path)
    _validate_suffix(
        file_path,
        relative_path=relative_path,
        allowed_suffixes=allowed_suffixes,
        purpose="write",
    )
    encoded = content.encode("utf-8")
    _workspace_blob_store(data_root, tenant_id, user_id).write_bytes(relative_path, encoded)


def write_workspace_file(
    data_root: str,
    tenant_id: int,
    user_id: int,
    relative_path: str,
    content: str,
    *,
    max_bytes: int,
    allowed_suffixes: frozenset[str],
    lock_timeout_seconds: float = _DEFAULT_WRITE_LOCK_TIMEOUT_SECONDS,
) -> dict[str, str]:
    with user_workspace_write_lock(tenant_id, user_id, timeout_seconds=lock_timeout_seconds):
        _write_workspace_file_unlocked(
            data_root,
            tenant_id,
            user_id,
            relative_path,
            content,
            max_bytes=max_bytes,
            allowed_suffixes=allowed_suffixes,
        )
    return {"path": relative_path}


def patch_workspace_file(
    data_root: str,
    tenant_id: int,
    user_id: int,
    relative_path: str,
    old_text: str,
    new_text: str,
    *,
    max_bytes: int,
    allowed_suffixes: frozenset[str],
    lock_timeout_seconds: float = _DEFAULT_WRITE_LOCK_TIMEOUT_SECONDS,
) -> dict[str, str]:
    with user_workspace_write_lock(tenant_id, user_id, timeout_seconds=lock_timeout_seconds):
        current = read_workspace_file(
            data_root,
            tenant_id,
            user_id,
            relative_path,
            max_bytes=max_bytes,
            allowed_suffixes=allowed_suffixes,
        )
        count = current.count(old_text)
        if count == 0:
            raise ValidationError(
                "old_text not found in file.",
                details={"code": "USER_WORKSPACE_PATCH_TEXT_NOT_FOUND", "path": relative_path},
            )
        if count > 1:
            raise ValidationError(
                "old_text must occur exactly once.",
                details={"code": "USER_WORKSPACE_PATCH_NOT_UNIQUE", "path": relative_path, "count": count},
            )
        updated = current.replace(old_text, new_text, 1)
        _write_workspace_file_unlocked(
            data_root,
            tenant_id,
            user_id,
            relative_path,
            updated,
            max_bytes=max_bytes,
            allowed_suffixes=allowed_suffixes,
        )
    return {"path": relative_path, "patched": True}
