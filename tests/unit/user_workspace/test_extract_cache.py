import pytest

from apps.shared.media_processing.dtos import ProcessedMediaArtifact
from apps.shared.user_workspace.extract_cache import load_cached_extract, store_cached_extract
from apps.shared.user_workspace.service import UserWorkspaceService


@pytest.mark.asyncio
async def test_extract_cache_roundtrip(tmp_path):
    digest = "a" * 64
    service = UserWorkspaceService(tenant_id=1, user_id=2, data_root=str(tmp_path))
    artifact = ProcessedMediaArtifact(
        mode="document",
        filename="a.txt",
        mime_type="text/plain",
        text="hello",
    )
    await store_cached_extract(
        service,
        content_sha256=digest,
        mode="document",
        source_file_ref="threads/t/a.txt",
        source_sha256=digest,
        artifact=artifact,
    )
    loaded = await load_cached_extract(
        service,
        content_sha256=digest,
        mode="document",
        expected_sha256=digest,
    )
    assert loaded == artifact

    stale = await load_cached_extract(
        service,
        content_sha256=digest,
        mode="document",
        expected_sha256="b" * 64,
    )
    assert stale is None