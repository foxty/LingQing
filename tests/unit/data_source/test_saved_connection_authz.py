"""ABAC checks for saved data source connection tests."""

from unittest.mock import AsyncMock, patch

import pytest

from apps.shared.common.domain.actor import ActorContext
from apps.shared.common.exceptions import AuthorizationError
from apps.shared.external_systems.data_source.repository import AssetMetadataRepository, DataSourceRepository
from apps.shared.external_systems.data_source.service import DataSourceService
from apps.shared.infra.db.models import User
from tests.helpers.data_source_fixtures import (
    create_data_source,
    create_tenant_user,
    seed_data_source_owner_policies,
)


@pytest.mark.asyncio
async def test_saved_connection_denied_for_non_owner_member(async_db_session):
    tenant, owner = await create_tenant_user(async_db_session, tenant_name="conn-t1", username="conn-owner")
    await seed_data_source_owner_policies(async_db_session, tenant.id, base_id=8900)

    other = User(username="conn-other", email=None, hashed_password="hashed", role="member", tenant_id=tenant.id)
    async_db_session.add(other)
    await async_db_session.commit()
    await async_db_session.refresh(other)

    data_source = await create_data_source(
        async_db_session,
        tenant_id=tenant.id,
        owner_id=owner.id,
        name="PrivateDS",
        managed=False,
    )

    service = DataSourceService(
        tenant_id=tenant.id,
        data_source_repo=DataSourceRepository(async_db_session),
        asset_repo=AssetMetadataRepository(async_db_session),
    )

    with pytest.raises(AuthorizationError):
        await service.test_saved_data_source_connection(
            data_source.id,
            actor=ActorContext(tenant_id=tenant.id, user_id=other.id, user_role="member"),
        )


@pytest.mark.asyncio
async def test_saved_connection_allowed_for_owner(async_db_session):
    tenant, owner = await create_tenant_user(async_db_session, tenant_name="conn-t2", username="conn-owner2")
    await seed_data_source_owner_policies(async_db_session, tenant.id, base_id=8910)

    data_source = await create_data_source(
        async_db_session,
        tenant_id=tenant.id,
        owner_id=owner.id,
        name="MyDS",
        managed=False,
    )

    service = DataSourceService(
        tenant_id=tenant.id,
        data_source_repo=DataSourceRepository(async_db_session),
        asset_repo=AssetMetadataRepository(async_db_session),
    )

    manager = AsyncMock()
    manager.__aenter__ = AsyncMock(return_value=manager)
    manager.__aexit__ = AsyncMock(return_value=False)
    manager.test_connection = AsyncMock(return_value=(True, "ok"))

    with patch(
        "apps.shared.external_systems.data_source.service.get_db_manager_for_datasource",
        return_value=manager,
    ):
        result = await service.test_saved_data_source_connection(
            data_source.id,
            actor=ActorContext(tenant_id=tenant.id, user_id=owner.id, user_role="member"),
        )

    assert result.success is True


@pytest.mark.asyncio
async def test_saved_connection_allowed_for_tenant_admin(async_db_session):
    tenant, owner = await create_tenant_user(async_db_session, tenant_name="conn-t3", username="conn-owner3")
    await seed_data_source_owner_policies(async_db_session, tenant.id, base_id=8920)

    admin = User(username="conn-admin", email=None, hashed_password="hashed", role="admin", tenant_id=tenant.id)
    async_db_session.add(admin)
    await async_db_session.commit()
    await async_db_session.refresh(admin)

    data_source = await create_data_source(
        async_db_session,
        tenant_id=tenant.id,
        owner_id=owner.id,
        name="AdminReachable",
        managed=False,
    )

    service = DataSourceService(
        tenant_id=tenant.id,
        data_source_repo=DataSourceRepository(async_db_session),
        asset_repo=AssetMetadataRepository(async_db_session),
    )

    manager = AsyncMock()
    manager.__aenter__ = AsyncMock(return_value=manager)
    manager.__aexit__ = AsyncMock(return_value=False)
    manager.test_connection = AsyncMock(return_value=(True, "ok"))

    with patch(
        "apps.shared.external_systems.data_source.service.get_db_manager_for_datasource",
        return_value=manager,
    ):
        result = await service.test_saved_data_source_connection(
            data_source.id,
            actor=ActorContext(tenant_id=tenant.id, user_id=admin.id, user_role="admin"),
            config_overlay=None,
        )

    assert result.success is True