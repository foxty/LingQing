"""List, read, and grep files in a user's persistent workspace directory."""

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
    resolve_path_under_root,
    write_utf8_file_atomic,
)
from apps.shared.user_workspace.domain import (
    ALLOWED_USER_WORKSPACE_SUFFIXES,
    DEFAULT_LIST_MAX_FILES,
    DEFAULT_READ_MAX_BYTES,
    DEFAULT_WRITE_LOCK_TIMEOUT_SECONDS,
    DEFAULT_WRITE_MAX_BYTES,
    MAX_LIST_MAX_FILES,
    normalize_workspace_path_prefix,
)

# In-process write serialization per (tenant_id, user_id), not per file. User workspace is
# agent-facing: one turn at a time per thread is the common case, so concurrent writes to the
# same path are very unlikely. A coarse lock keeps patch read-modify-write simple (see live-app
# per-app lock). threading.Lock does not coordinate across API workers; if multiple processes
# share one DATA_ROOT, add OS flock or Postgres advisory locks at the application/tool layer.
_USER_WORKSPACE_LOCKS: dict[tuple[int, int], threading.Lock] = {}
_USER_WORKSPACE_LOCK_GUARD = threading.Lock()


@contextmanager
def user_workspace_write_lock(
    tenant_id: int,
    user_id: int,
    *,
    timeout_seconds: float = DEFAULT_WRITE_LOCK_TIMEOUT_SECONDS,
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


def _validate_workspace_suffix(file_path: Path, *, relative_path: str, action: str) -> None:
    suffix = file_path.suffix.lower()
    if suffix not in ALLOWED_USER_WORKSPACE_SUFFIXES:
        raise ValidationError(
            f"File suffix '{suffix or '(none)'}' is not allowed for {action}.",
            details={"path": relative_path},
        )


def workspace_root(data_root: str, tenant_id: int, user_id: int, *, create: bool = False) -> Path:
    path = Path(get_tenant_bash_workspace_dir(data_root, tenant_id, user_id))
    if create:
        path.mkdir(parents=True, exist_ok=True)
    return path


def _resolve_relative(root: Path, relative_path: str) -> Path:
    return resolve_path_under_root(root, relative_path, root_label="user workspace")


def list_workspace_files(
    data_root: str,
    tenant_id: int,
    user_id: int,
    *,
    path_prefix: str = "",
    name_glob: str | None = None,
    max_files: int = DEFAULT_LIST_MAX_FILES,
) -> dict[str, Any]:
    """List workspace paths with optional subdir prefix, basename glob, and cap."""
    prefix = normalize_workspace_path_prefix(path_prefix)
    root = workspace_root(data_root, tenant_id, user_id, create=True)
    if prefix:
        _resolve_relative(root, prefix)  # traversal guard for prefix
    glob_pattern = (name_glob or "").strip() or None
    cap = min(max(1, int(max_files)), MAX_LIST_MAX_FILES)

    matched: list[str] = []
    for rel in list_relative_files(root):
        if prefix and not (rel == prefix or rel.startswith(f"{prefix}/")):
            continue
        if glob_pattern is not None and not fnmatch.fnmatch(Path(rel).name, glob_pattern):
            continue
        matched.append(rel)

    truncated = len(matched) > cap
    files = matched[:cap]
    return {
        "files": files,
        "path_prefix": prefix,
        "name_glob": glob_pattern,
        "truncated": truncated,
        "total_matched": len(matched),
    }


def grep_workspace_files(
    data_root: str,
    tenant_id: int,
    user_id: int,
    pattern: str,
    *,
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
        allowed_suffixes=ALLOWED_USER_WORKSPACE_SUFFIXES,
    )


def read_workspace_file(
    data_root: str,
    tenant_id: int,
    user_id: int,
    relative_path: str,
    *,
    max_bytes: int = DEFAULT_READ_MAX_BYTES,
) -> str:
    root = workspace_root(data_root, tenant_id, user_id, create=False)
    file_path = _resolve_relative(root, relative_path)
    _validate_workspace_suffix(file_path, relative_path=relative_path, action="read")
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
    max_bytes: int = DEFAULT_WRITE_MAX_BYTES,
) -> None:
    encoded_len = len(content.encode("utf-8"))
    if encoded_len > max_bytes:
        raise ValidationError(
            f"Content exceeds max size ({max_bytes} bytes).",
            details={"path": relative_path, "size": encoded_len},
        )
    root = workspace_root(data_root, tenant_id, user_id, create=True)
    file_path = _resolve_relative(root, relative_path)
    _validate_workspace_suffix(file_path, relative_path=relative_path, action="write")
    write_utf8_file_atomic(file_path, content)


def write_workspace_file(
    data_root: str,
    tenant_id: int,
    user_id: int,
    relative_path: str,
    content: str,
    *,
    max_bytes: int = DEFAULT_WRITE_MAX_BYTES,
    lock_timeout_seconds: float = DEFAULT_WRITE_LOCK_TIMEOUT_SECONDS,
) -> dict[str, str]:
    with user_workspace_write_lock(tenant_id, user_id, timeout_seconds=lock_timeout_seconds):
        _write_workspace_file_unlocked(
            data_root, tenant_id, user_id, relative_path, content, max_bytes=max_bytes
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
    lock_timeout_seconds: float = DEFAULT_WRITE_LOCK_TIMEOUT_SECONDS,
) -> dict[str, str]:
    with user_workspace_write_lock(tenant_id, user_id, timeout_seconds=lock_timeout_seconds):
        current = read_workspace_file(data_root, tenant_id, user_id, relative_path)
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
        _write_workspace_file_unlocked(data_root, tenant_id, user_id, relative_path, updated)
    return {"path": relative_path, "patched": True}