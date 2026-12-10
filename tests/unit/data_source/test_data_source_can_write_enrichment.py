"""DataSourceService attaches actor-scoped can_write on list/get responses."""

from __future__ import annotations

import pytest

from apps.shared.common.domain.actor import ActorContext
from apps.shared.common.domain.types import RESOURCE_TYPE_DATA_SOURCE
from apps.shared.external_systems.data_source.repository import AssetMetadataRepository, DataSourceRepository
from apps.shared.external_systems.data_source.service import DataSourceService
from apps.shared.infra.db.models import AclGrant, ResourceAcl, User
from tests.helpers.data_source_fixtures import (
    create_data_source,
    create_tenant_user,
    seed_data_source_owner_policies,
)


async def _grant_data_source_read_acl(
    session,
    *,
    tenant_id: int,
    data_source_id: int,
    owner_id: int,
    grantee_user_id: int,
) -> None:
    session.add(
        ResourceAcl(
            tenant_id=tenant_id,
            resource_type=RESOURCE_TYPE_DATA_SOURCE,
            resource_id=data_source_id,
            owner_id=owner_id,
            status="active",
        )
    )
    session.add(
        AclGrant(
            tenant_id=tenant_id,
            resource_type=RESOURCE_TYPE_DATA_SOURCE,
            resource_id=data_source_id,
            principal_type="user",
            principal_id=str(grantee_user_id),
            permission="read",
            effect="allow",
            created_by=owner_id,
        )
    )
    await session.commit()


@pytest.mark.asyncio
async def test_owner_data_source_response_has_can_write(async_db_session):
    tenant, owner = await create_tenant_user(
        async_db_session,
        tenant_name="ds-can-write-owner",
        username="ds-owner-can-write",
    )
    await seed_data_source_owner_policies(async_db_session, tenant.id, base_id=9300)

    data_source = await create_data_source(
        async_db_session,
        tenant_id=tenant.id,
        owner_id=owner.id,
        name="ds_owner_write",
        managed=False,
    )

    service = DataSourceService(
        tenant_id=tenant.id,
        data_source_repo=DataSourceRepository(async_db_session),
        asset_repo=AssetMetadataRepository(async_db_session),
    )
    actor = ActorContext(tenant_id=tenant.id, user_id=owner.id, user_role="member")

    by_id = await service.get_data_source_for_actor(data_source_id=data_source.id, actor=actor)
    assert by_id.can_write is True

    items, _ = await service.list_data_source_responses_paginated_for_actor(
        actor=actor,
        page=1,
        page_size=10,
    )
    match = next(item for item in items if item.id == data_source.id)
    assert match.can_write is True


@pytest.mark.asyncio
async def test_acl_read_only_grantee_has_can_write_false(async_db_session):
    tenant, owner = await create_tenant_user(
        async_db_session,
        tenant_name="ds-can-write-acl",
        username="ds-owner-acl",
    )
    await seed_data_source_owner_policies(async_db_session, tenant.id, base_id=9310)

    peer = User(
        username="ds-peer-read",
        email=None,
        hashed_password="hashed",
        role="member",
        tenant_id=tenant.id,
    )
    async_db_session.add(peer)
    await async_db_session.commit()
    await async_db_session.refresh(peer)

    data_source = await create_data_source(
        async_db_session,
        tenant_id=tenant.id,
        owner_id=owner.id,
        name="ds_shared_read",
        managed=False,
    )
    await _grant_data_source_read_acl(
        async_db_session,
        tenant_id=tenant.id,
        data_source_id=data_source.id,
        owner_id=owner.id,
        grantee_user_id=peer.id,
    )

    service = DataSourceService(
        tenant_id=tenant.id,
        data_source_repo=DataSourceRepository(async_db_session),
        asset_repo=AssetMetadataRepository(async_db_session),
    )
    actor = ActorContext(tenant_id=tenant.id, user_id=peer.id, user_role="member")

    by_id = await service.get_data_source_for_actor(data_source_id=data_source.id, actor=actor)
    assert by_id.can_write is False

    items, _ = await service.list_data_source_responses_paginated_for_actor(
        actor=actor,
        page=1,
        page_size=10,
    )
    match = next(item for item in items if item.id == data_source.id)
    assert match.can_write is False