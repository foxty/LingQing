"""Ensure structured extract artifacts (workspace cache + processing pipeline)."""

from __future__ import annotations

import hashlib

from apps.shared.common.exceptions import ResourceNotFoundError
from apps.shared.infra.db.session import app_db_session
from apps.shared.infra.storage.factory import get_object_store
from apps.shared.media_processing.domain import MediaProcessingError, ProcessingMode, resolve_processing_mode
from apps.shared.media_processing.dtos import ProcessedMediaArtifact
from apps.shared.media_processing.pipeline import ProcessingPipeline
from apps.shared.media_processing.service import MediaProcessingService
from apps.shared.user_workspace.extract_cache import load_cached_extract, store_cached_extract
from apps.shared.user_workspace.service import UserWorkspaceService
from apps.tenant_app_service.agents.extract.authorized_source import AuthorizedFileSource


def _workspace_service(tenant_id: int, user_id: int) -> UserWorkspaceService:
    return UserWorkspaceService.for_actor(tenant_id=tenant_id, user_id=user_id)


async def ensure_extracted(
    source: AuthorizedFileSource,
    *,
    user_id: int,
    mode: ProcessingMode | None = None,
    pipeline: ProcessingPipeline | None = None,
) -> ProcessedMediaArtifact:
    selected_mode = resolve_processing_mode(source.kind, mode)
    workspace = _workspace_service(source.tenant_id, user_id)

    cached = await load_cached_extract(
        workspace,
        content_sha256=source.sha256,
        mode=selected_mode,
        expected_sha256=source.sha256,
    )
    if cached is not None:
        return cached

    try:
        data = await source.read_original_bytes()
    except FileNotFoundError as exc:
        raise ResourceNotFoundError("File is not available.") from exc
    content_sha = hashlib.sha256(data).hexdigest().lower()

    try:
        artifact = await (pipeline or ProcessingPipeline()).process(
            data=data,
            filename=source.filename,
            mime_type=source.mime_type,
            mode=selected_mode,
        )
    except MediaProcessingError:
        raise

    await store_cached_extract(
        workspace,
        content_sha256=content_sha,
        mode=selected_mode,
        source_file_ref=source.file_ref,
        source_sha256=content_sha,
        artifact=artifact,
    )
    return artifact


async def read_media_bytes(tenant_id: int, thread_id: str, media_id: str) -> bytes:
    async with app_db_session() as db:
        asset = await MediaProcessingService(db).get(tenant_id, thread_id, media_id)
        if asset is None:
            raise ResourceNotFoundError("File is not available.")
        return await MediaProcessingService(db, storage=get_object_store()).read(asset)
