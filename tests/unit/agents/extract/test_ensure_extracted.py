from unittest.mock import AsyncMock, patch

import pytest

from apps.shared.media_processing.domain import MediaProcessingError
from apps.shared.media_processing.dtos import ProcessedMediaArtifact
from apps.shared.media_processing.pipeline import ProcessingPipeline
from apps.shared.user_workspace.service import UserWorkspaceService
from apps.tenant_app_service.agents.extract.authorized_source import AuthorizedFileSource
from apps.tenant_app_service.agents.extract.ensure_extracted import ensure_extracted

_DIGEST = "a" * 64


def _source(**kwargs) -> AuthorizedFileSource:
    defaults = {
        "file_ref": "threads/x.pdf",
        "filename": "x.pdf",
        "mime_type": "application/pdf",
        "kind": "file",
        "sha256": _DIGEST,
        "tenant_id": 3,
        "read_bytes": AsyncMock(return_value=b"%PDF-1.7\n%%EOF"),
    }
    defaults.update(kwargs)
    return AuthorizedFileSource(**defaults)


@pytest.mark.asyncio
async def test_ensure_extracted_uses_workspace_cache_hit():
    artifact = ProcessedMediaArtifact(
        mode="document", filename="x.txt", mime_type="text/plain", text="cached"
    )
    with patch(
        "apps.tenant_app_service.agents.extract.ensure_extracted.load_cached_extract",
        new=AsyncMock(return_value=artifact),
    ):
        result = await ensure_extracted(_source(), user_id=9)
    assert result == artifact


@pytest.mark.asyncio
async def test_ensure_extracted_runs_pipeline_on_miss():
    pipeline = ProcessingPipeline(document_parser=AsyncMock(return_value="fresh"))
    workspace = UserWorkspaceService.for_actor(tenant_id=3, user_id=9)
    with (
        patch(
            "apps.tenant_app_service.agents.extract.ensure_extracted.load_cached_extract",
            new=AsyncMock(return_value=None),
        ),
        patch(
            "apps.tenant_app_service.agents.extract.ensure_extracted._workspace_service",
            return_value=workspace,
        ),
        patch(
            "apps.tenant_app_service.agents.extract.ensure_extracted.store_cached_extract",
            new=AsyncMock(),
        ) as store,
    ):
        result = await ensure_extracted(_source(), user_id=9, pipeline=pipeline)
    assert result.text == "fresh"
    store.assert_awaited_once()


@pytest.mark.asyncio
async def test_ensure_extracted_propagates_media_processing_error():
    pipeline = ProcessingPipeline(document_parser=AsyncMock(side_effect=RuntimeError("boom")))
    workspace = UserWorkspaceService.for_actor(tenant_id=3, user_id=9)
    with (
        patch(
            "apps.tenant_app_service.agents.extract.ensure_extracted.load_cached_extract",
            new=AsyncMock(return_value=None),
        ),
        patch(
            "apps.tenant_app_service.agents.extract.ensure_extracted._workspace_service",
            return_value=workspace,
        ),
    ):
        with pytest.raises(MediaProcessingError):
            await ensure_extracted(_source(), user_id=9, pipeline=pipeline)