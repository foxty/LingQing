"""List, read, and grep files in a user's persistent workspace directory.

I/O only: callers supply path normalization, suffix allowlists, and size caps.
"""

from __future__ import annotations

import fnmatch
import threading
from contextlib import contextmanager
from pathlib import Path
from typing import Any

from apps.shared.common.data_paths import get_tenant_bash_workspace_dir
from apps.shared.common.exceptions import ValidationError
from apps.shared.infra.fs_text import (
    DEFAULT_GREP_MAX_FILE_BYTES,
    DEFAULT_GREP_MAX_MATCHES,
    grep_files_under_root,
    list_relative_files,
    list_scoped_relative_files,
    resolve_path_under_root,
    write_utf8_file_atomic,
)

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
    root = workspace_root(data_root, tenant_id, user_id, create=True)
    target = _resolve_relative(root, path_prefix) if path_prefix else root
    if not target.is_dir():
        raise ValidationError("Directory not found.", details={"path": path_prefix or "/"})

    glob_pattern = (name_glob or "").strip() or None
    folders: list[str] = []
    files: list[str] = []
    truncated = False

    try:
        entries = sorted(target.iterdir(), key=lambda p: p.name.lower())
    except OSError as e:
        raise ValidationError("Directory not readable.", details={"path": path_prefix}) from e

    for entry in entries:
        name = entry.name
        if hide_dotfiles and name.startswith("."):
            continue
        if entry.is_dir():
            folders.append(name)
        elif entry.is_file():
            if glob_pattern is not None and not fnmatch.fnmatch(name, glob_pattern):
                continue
            files.append(name)
        if len(folders) + len(files) >= max_entries:
            truncated = True
            break

    return {
        "folders": folders,
        "files": files,
        "path_prefix": path_prefix,
        "name_glob": glob_pattern,
        "truncated": truncated,
    }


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
    root = workspace_root(data_root, tenant_id, user_id, create=True)
    if path_prefix:
        _resolve_relative(root, path_prefix)
    return list_scoped_relative_files(
        root,
        path_prefix=path_prefix,
        name_glob=name_glob,
        max_files=max_files,
        root_label="user workspace",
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
    root = workspace_root(data_root, tenant_id, user_id, create=True)
    files = list_relative_files(root)
    return grep_files_under_root(
        root,
        files,
        pattern,
        resolve_relative=_resolve_relative,
        case_insensitive=case_insensitive,
        max_matches=max_matches,
        max_file_bytes=max_file_bytes,
        allowed_suffixes=allowed_suffixes,
    )


def read_workspace_file_bytes(
    data_root: str,
    tenant_id: int,
    user_id: int,
    relative_path: str,
    *,
    max_bytes: int,
    allowed_suffixes: frozenset[str],
) -> bytes:
    root = workspace_root(data_root, tenant_id, user_id, create=False)
    file_path = _resolve_relative(root, relative_path)
    _validate_suffix(
        file_path,
        relative_path=relative_path,
        allowed_suffixes=allowed_suffixes,
        purpose="HTTP serve",
    )
    try:
        st = file_path.stat()
    except OSError as e:
        raise ValidationError("File not found or unreadable.", details={"path": relative_path}) from e
    if st.st_size > max_bytes:
        raise ValidationError(
            f"File exceeds max size ({max_bytes} bytes).",
            details={"path": relative_path, "size": st.st_size},
        )
    try:
        return file_path.read_bytes()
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
    root = workspace_root(data_root, tenant_id, user_id, create=False)
    file_path = _resolve_relative(root, relative_path)
    _validate_suffix(
        file_path,
        relative_path=relative_path,
        allowed_suffixes=allowed_suffixes,
        purpose="read",
    )
    try:
        st = file_path.stat()
    except OSError as e:
        raise ValidationError("File not found or unreadable.", details={"path": relative_path}) from e
    if st.st_size > max_bytes:
        raise ValidationError(
            f"File exceeds max size ({max_bytes} bytes).",
            details={"path": relative_path, "size": st.st_size},
        )
    try:
        return file_path.read_text(encoding="utf-8")
    except OSError as e:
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
    write_utf8_file_atomic(file_path, content)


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
