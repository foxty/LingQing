"""Cross-tenant guard for manual asset metadata sync."""

from datetime import datetime, timezone
from unittest.mock import AsyncMock

import pytest
from sqlalchemy import select

from apps.shared.common.domain.types import RESOURCE_TYPE_ASSET
from apps.shared.external_systems.data_source.asset_metadata_service import AssetMetadataService
from apps.shared.external_systems.data_source.repository import AssetMetadataRepository
from apps.shared.external_systems.data_source.schemas import DiscoveredAsset
from apps.shared.infra.db.models import ResourceIndex
from tests.helpers.data_source_fixtures import create_asset, create_data_source, create_tenant_user


class _DbManagerStub:
    def __init__(self):
        self.discover_asset = AsyncMock(
            return_value=DiscoveredAsset(
                name="orders",
                type="table",
                row_count=9999,
                columns=[],
                description="attacker overwrite",
            )
        )

    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, exc, tb):
        return False


@pytest.mark.asyncio
async def test_sync_asset_metadata_rejects_cross_tenant_asset_without_side_effects(async_db_session):
    tenant_a, _owner_a = await create_tenant_user(
        async_db_session, tenant_name="sync-guard-a", username="sync-owner-a"
    )
    tenant_b, owner_b = await create_tenant_user(
        async_db_session, tenant_name="sync-guard-b", username="sync-owner-b"
    )

    ds_a = await create_data_source(
        async_db_session,
        tenant_id=tenant_a.id,
        owner_id=_owner_a.id,
        name="AttackerWarehouse",
    )
    ds_b = await create_data_source(
        async_db_session,
        tenant_id=tenant_b.id,
        owner_id=owner_b.id,
        name="VictimWarehouse",
    )

    victim_asset = await create_asset(
        async_db_session,
        data_source_id=ds_b.id,
        owner_id=owner_b.id,
        asset_name="orders",
    )
    victim_asset.row_count = 42
    victim_asset.columns = [{"name": "id", "data_type": "INTEGER"}]
    victim_asset.meta = {"description": "victim-meta"}
    victim_synced_at = datetime(2025, 6, 1, 12, 0, tzinfo=timezone.utc)
    victim_asset.last_metadata_synced_at = victim_synced_at
    async_db_session.add(victim_asset)
    await async_db_session.commit()
    await async_db_session.refresh(victim_asset)

    victim_index_raw = {"text": "victim searchable text", "meta": {}}
    async_db_session.add(
        ResourceIndex(
            tenant_id=tenant_b.id,
            resource_type=RESOURCE_TYPE_ASSET,
            resource_id=victim_asset.id,
            owner_id=owner_b.id,
            parent_id=ds_b.id,
            tokenized_content="orders victim",
            raw_content=victim_index_raw,
            content_updated_at=victim_asset.updated_at,
        )
    )
    await async_db_session.commit()

    db_manager = _DbManagerStub()
    attacker_service = AssetMetadataService(tenant_id=tenant_a.id, db_session=async_db_session)

    with pytest.raises(ValueError, match=f"Asset not found: asset_id={victim_asset.id}"):
        await attacker_service.sync_asset_metadata(
            asset_id=victim_asset.id,
            data_source_id=ds_a.id,
            db_manager=db_manager,
            force=True,
        )

    db_manager.discover_asset.assert_not_awaited()

    repo = AssetMetadataRepository(async_db_session)
    unchanged = await repo.get_by_id(victim_asset.id)
    assert unchanged is not None
    assert unchanged.row_count == 42
    assert unchanged.columns == [{"name": "id", "data_type": "INTEGER"}]
    assert unchanged.meta == {"description": "victim-meta"}
    assert unchanged.last_metadata_synced_at is not None
    assert unchanged.last_metadata_synced_at.replace(tzinfo=timezone.utc) == victim_synced_at

    index_row = (
        await async_db_session.execute(
            select(ResourceIndex).where(
                ResourceIndex.tenant_id == tenant_b.id,
                ResourceIndex.resource_type == RESOURCE_TYPE_ASSET,
                ResourceIndex.resource_id == victim_asset.id,
            )
        )
    ).scalar_one()
    assert index_row.raw_content == victim_index_raw