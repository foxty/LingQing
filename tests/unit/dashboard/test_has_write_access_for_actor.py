"""Dashboard actor write capability (owner, ACL grants)."""

import uuid

import pytest

from apps.shared.common.domain.actor import ActorContext
from sqlalchemy import select

from apps.shared.common.domain.types import RESOURCE_TYPE_DASHBOARD
from apps.shared.dashboard.service import DashboardService
from apps.shared.infra.db.models import AclGrant, Dashboard
from tests.helpers.artifact_access_fixtures import (
    create_standalone_artifact,
    create_tenant_with_users,
    grant_artifact_acl,
)


def _suffix() -> str:
    return uuid.uuid4().hex[:8]


@pytest.mark.asyncio
async def test_has_write_access_owner_and_acl_grants(async_db_session):
    tenant, owner, peer = await create_tenant_with_users(
        async_db_session,
        owner_username=f"owner_{_suffix()}",
        peer_username=f"peer_{_suffix()}",
    )
    dashboard = Dashboard(
        tenant_id=tenant.id,
        name=f"dash_{_suffix()}",
        description=None,
        config={},
        owner_id=owner.id,
    )
    async_db_session.add(dashboard)
    await async_db_session.flush()
    await create_standalone_artifact(
        async_db_session,
        tenant_id=tenant.id,
        owner_id=owner.id,
        resource_id=dashboard.id,
        artifact_type=RESOURCE_TYPE_DASHBOARD,
        title=dashboard.name,
    )

    service = DashboardService.create(tenant_id=tenant.id, db_session=async_db_session)
    owner_actor = ActorContext(tenant_id=tenant.id, user_id=owner.id, user_role=owner.role)
    peer_actor = ActorContext(tenant_id=tenant.id, user_id=peer.id, user_role=peer.role)

    assert await service.has_write_access_for_actor(dashboard_id=dashboard.id, actor=owner_actor)

    await grant_artifact_acl(
        async_db_session,
        tenant_id=tenant.id,
        artifact_type=RESOURCE_TYPE_DASHBOARD,
        resource_id=dashboard.id,
        owner_id=owner.id,
        grantee_user_id=peer.id,
        permission="read",
    )
    assert not await service.has_write_access_for_actor(dashboard_id=dashboard.id, actor=peer_actor)

    grant = (
        await async_db_session.execute(
            select(AclGrant).where(
                AclGrant.tenant_id == tenant.id,
                AclGrant.resource_type == RESOURCE_TYPE_DASHBOARD,
                AclGrant.resource_id == dashboard.id,
                AclGrant.principal_id == str(peer.id),
            )
        )
    ).scalar_one()
    grant.permission = "write"
    await async_db_session.commit()
    assert await service.has_write_access_for_actor(dashboard_id=dashboard.id, actor=peer_actor)