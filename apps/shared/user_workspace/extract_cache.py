"""Workspace-persisted extract cache (``.cache/extract/``; agent layer only)."""

from __future__ import annotations

import asyncio
import json
from typing import Any

from pydantic import BaseModel, ConfigDict

from apps.shared.common.exceptions import ValidationError
from apps.shared.infra.storage.local_object_store import ObjectNotFoundError
from apps.shared.infra.user_workspace.fs import user_workspace_write_lock
from apps.shared.media_processing.dtos import ProcessedMediaArtifact
from apps.shared.user_workspace.blob_store import UserWorkspaceBlobStore
from apps.shared.user_workspace.domain import (
    DEFAULT_BINARY_WORKSPACE_WRITE_MAX_BYTES,
    RESERVED_WORKSPACE_PREFIX,
    normalize_workspace_relative_path,
)
from apps.shared.user_workspace.service import UserWorkspaceService

_EXTRACT_CACHE_PREFIX = f"{RESERVED_WORKSPACE_PREFIX}extract/"


class CachedExtractEnvelope(BaseModel):
    model_config = ConfigDict(frozen=True)

    source_file_ref: str
    source_sha256: str
    artifact: ProcessedMediaArtifact


def extract_cache_relative_path(*, content_sha256: str, mode: str) -> str:
    digest = (content_sha256 or "").strip().lower()
    if len(digest) < 8:
        raise ValueError("content_sha256 required for extract cache path")
    safe_mode = (mode or "").strip().replace("/", "_") or "document"
    return f"{_EXTRACT_CACHE_PREFIX}{digest[:32]}_{safe_mode}.json"


def _blob_store(service: UserWorkspaceService) -> UserWorkspaceBlobStore:
    return UserWorkspaceBlobStore.for_user(
        tenant_id=service.tenant_id,
        user_id=service.user_id,
        data_root=service.data_root,
    )


def _assert_extract_cache_relative(path: str) -> str:
    try:
        relative = normalize_workspace_relative_path(path)
    except ValueError as exc:
        raise ValidationError(str(exc)) from exc
    if not relative.startswith(_EXTRACT_CACHE_PREFIX) or not relative.endswith(".json"):
        raise ValidationError("Path is not under the extract cache.")
    return relative


def _read_extract_cache_bytes(service: UserWorkspaceService, path: str) -> bytes:
    relative_path = _assert_extract_cache_relative(path)
    store = _blob_store(service)
    meta = store.head(relative_path)
    if not meta.exists:
        raise ObjectNotFoundError(relative_path)
    max_bytes = DEFAULT_BINARY_WORKSPACE_WRITE_MAX_BYTES
    if meta.size > max_bytes:
        raise ValidationError(
            f"Content exceeds max size ({max_bytes} bytes).",
            details={"path": relative_path, "size": meta.size},
        )
    return store.read_bytes(relative_path)


def _write_extract_cache_bytes(service: UserWorkspaceService, path: str, data: bytes) -> None:
    relative_path = _assert_extract_cache_relative(path)
    max_bytes = DEFAULT_BINARY_WORKSPACE_WRITE_MAX_BYTES
    if len(data) > max_bytes:
        raise ValidationError(
            f"Content exceeds max size ({max_bytes} bytes).",
            details={"path": relative_path, "size": len(data)},
        )
    store = _blob_store(service)
    with user_workspace_write_lock(service.tenant_id, service.user_id):
        store.write_bytes(relative_path, data)


def _load_cached_extract_sync(
    service: UserWorkspaceService,
    *,
    content_sha256: str,
    mode: str,
    expected_sha256: str,
) -> ProcessedMediaArtifact | None:
    relative = extract_cache_relative_path(content_sha256=content_sha256, mode=mode)
    try:
        raw = _read_extract_cache_bytes(service, relative)
    except Exception:
        return None
    try:
        payload: dict[str, Any] = json.loads(raw.decode("utf-8"))
        envelope = CachedExtractEnvelope.model_validate(payload)
    except Exception:
        return None
    if envelope.source_sha256.lower() != expected_sha256.lower():
        return None
    return envelope.artifact


def _store_cached_extract_sync(
    service: UserWorkspaceService,
    *,
    content_sha256: str,
    mode: str,
    source_file_ref: str,
    source_sha256: str,
    artifact: ProcessedMediaArtifact,
) -> None:
    relative = extract_cache_relative_path(content_sha256=content_sha256, mode=mode)
    envelope = CachedExtractEnvelope(
        source_file_ref=source_file_ref,
        source_sha256=source_sha256.lower(),
        artifact=artifact,
    )
    data = json.dumps(envelope.model_dump(mode="json"), ensure_ascii=False).encode("utf-8")
    _write_extract_cache_bytes(service, relative, data)


async def load_cached_extract(
    service: UserWorkspaceService,
    *,
    content_sha256: str,
    mode: str,
    expected_sha256: str,
) -> ProcessedMediaArtifact | None:
    return await asyncio.to_thread(
        _load_cached_extract_sync,
        service,
        content_sha256=content_sha256,
        mode=mode,
        expected_sha256=expected_sha256,
    )


async def store_cached_extract(
    service: UserWorkspaceService,
    *,
    content_sha256: str,
    mode: str,
    source_file_ref: str,
    source_sha256: str,
    artifact: ProcessedMediaArtifact,
) -> None:
    await asyncio.to_thread(
        _store_cached_extract_sync,
        service,
        content_sha256=content_sha256,
        mode=mode,
        source_file_ref=source_file_ref,
        source_sha256=source_sha256,
        artifact=artifact,
    )
