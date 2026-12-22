"""Unit tests for ArtifactRepository.update_title_for_resource."""

from uuid import uuid4

import pytest

from apps.shared.artifact.repository import ArtifactRepository
from tests.helpers.artifact_access_fixtures import create_standalone_artifact, create_tenant_with_users


def _suffix() -> str:
    return uuid4().hex[:8]


@pytest.mark.asyncio
async def test_update_title_for_resource_updates_all_matching_rows(async_db_session):
    tenant, owner, _peer = await create_tenant_with_users(
        async_db_session,
        owner_username=f"owner_{_suffix()}",
        peer_username=f"peer_{_suffix()}",
    )
    resource_id = 9000 + int(_suffix(), 16) % 1000
    artifact = await create_standalone_artifact(
        async_db_session,
        tenant_id=tenant.id,
        owner_id=owner.id,
        resource_id=resource_id,
        title="Before",
    )
    repo = ArtifactRepository(async_db_session)

    updated_count = await repo.update_title_for_resource(
        tenant_id=tenant.id,
        artifact_type="report",
        resource_id=resource_id,
        title="After",
    )

    assert updated_count == 1
    await async_db_session.refresh(artifact)
    assert artifact.title == "After"