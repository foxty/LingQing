"""ACL share routes must not resolve users outside the caller tenant."""

import pytest
from fastapi import HTTPException
from sqlalchemy import select

from apps.shared.common.domain.types import RESOURCE_TYPE_DASHBOARD
from apps.shared.infra.db.models import AclGrant, Dashboard, ResourceAcl, Tenant, User
from apps.shared.schemas.user import UserDTO
from apps.tenant_app_service.routers.acl_shares import AclShareRequest, list_resource_shares, share_resource
from tests.helpers.document_fixtures import create_tenant_user


@pytest.mark.asyncio
async def test_share_resource_rejects_cross_tenant_user_id(async_db_session):
    tenant_a, owner_a = await create_tenant_user(async_db_session, tenant_name="acl-a", username="owner-a")
    tenant_b = Tenant(name="acl-b", slug="acl-b", config=None)
    async_db_session.add(tenant_b)
    await async_db_session.commit()
    await async_db_session.refresh(tenant_b)
    victim = User(
        username="leaked-name",
        email=None,
        hashed_password="hashed",
        role="member",
        tenant_id=tenant_b.id,
    )
    async_db_session.add(victim)
    await async_db_session.commit()
    await async_db_session.refresh(victim)

    dashboard = Dashboard(
        tenant_id=tenant_a.id,
        name="My board",
        description=None,
        config={},
        owner_id=owner_a.id,
    )
    async_db_session.add(dashboard)
    await async_db_session.commit()
    await async_db_session.refresh(dashboard)

    current_user = UserDTO(
        id=owner_a.id,
        username=owner_a.username,
        role="member",
        tenant_id=tenant_a.id,
        tenant_name=tenant_a.name,
    )
    request = AclShareRequest(user_id=victim.id, permission="read")

    with pytest.raises(HTTPException) as exc_info:
        await share_resource(
            RESOURCE_TYPE_DASHBOARD,
            dashboard.id,
            request,
            current_user=current_user,
            db=async_db_session,
        )

    assert exc_info.value.status_code == 404
    grants = (await async_db_session.execute(select(AclGrant))).scalars().all()
    assert grants == []


@pytest.mark.asyncio
async def test_share_resource_rejects_unknown_user_in_same_tenant(async_db_session):
    tenant, owner = await create_tenant_user(async_db_session, tenant_name="acl-c", username="owner-c")
    dashboard = Dashboard(
        tenant_id=tenant.id,
        name="Board",
        description=None,
        config={},
        owner_id=owner.id,
    )
    async_db_session.add(dashboard)
    await async_db_session.commit()
    await async_db_session.refresh(dashboard)

    current_user = UserDTO(
        id=owner.id,
        username=owner.username,
        role="member",
        tenant_id=tenant.id,
        tenant_name=tenant.name,
    )

    with pytest.raises(HTTPException) as exc_info:
        await share_resource(
            RESOURCE_TYPE_DASHBOARD,
            dashboard.id,
            AclShareRequest(user_id=999_999, permission="read"),
            current_user=current_user,
            db=async_db_session,
        )

    assert exc_info.value.status_code == 404


@pytest.mark.asyncio
async def test_list_shares_does_not_leak_cross_tenant_username(async_db_session):
    tenant_a, owner_a = await create_tenant_user(async_db_session, tenant_name="acl-d", username="owner-d")
    tenant_b = Tenant(name="acl-e", slug="acl-e", config=None)
    async_db_session.add(tenant_b)
    await async_db_session.commit()
    await async_db_session.refresh(tenant_b)
    outsider = User(
        username="must-not-appear",
        email=None,
        hashed_password="hashed",
        role="member",
        tenant_id=tenant_b.id,
    )
    async_db_session.add(outsider)
    await async_db_session.commit()
    await async_db_session.refresh(outsider)

    dashboard = Dashboard(
        tenant_id=tenant_a.id,
        name="Shared board",
        description=None,
        config={},
        owner_id=owner_a.id,
    )
    async_db_session.add(dashboard)
    await async_db_session.commit()
    await async_db_session.refresh(dashboard)

    async_db_session.add(
        ResourceAcl(
            tenant_id=tenant_a.id,
            resource_type=RESOURCE_TYPE_DASHBOARD,
            resource_id=dashboard.id,
            owner_id=owner_a.id,
            status="active",
        )
    )
    async_db_session.add(
        AclGrant(
            tenant_id=tenant_a.id,
            resource_type=RESOURCE_TYPE_DASHBOARD,
            resource_id=dashboard.id,
            principal_type="user",
            principal_id=str(outsider.id),
            permission="read",
            effect="allow",
            created_by=owner_a.id,
        )
    )
    await async_db_session.commit()

    current_user = UserDTO(
        id=owner_a.id,
        username=owner_a.username,
        role="member",
        tenant_id=tenant_a.id,
        tenant_name=tenant_a.name,
    )
    response = await list_resource_shares(
        RESOURCE_TYPE_DASHBOARD,
        dashboard.id,
        current_user=current_user,
        db=async_db_session,
    )

    assert len(response.shares) == 1
    assert response.shares[0].shared_with_username is None
    assert "must-not-appear" not in str(response.model_dump())