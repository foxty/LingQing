"""ACL share routes: organization-wide (tenant principal) grants."""

import pytest
from pydantic import ValidationError
from sqlalchemy import select

from apps.shared.common.domain.types import ACL_PRINCIPAL_TENANT, RESOURCE_TYPE_API_CONNECTOR, acl_tenant_principal_id
from apps.shared.external_systems.api_connector.domain import RatePolicyDomain
from apps.shared.external_systems.api_connector.service import ApiConnectorService
from apps.shared.infra.db.models import AclGrant, ApiConnector, User
from apps.shared.schemas.user import UserDTO
from apps.tenant_app_service.routers.acl_shares import (
    AclShareRequest,
    list_resource_shares,
    revoke_tenant_share,
    share_resource,
)
from tests.helpers.document_fixtures import create_tenant_user


@pytest.mark.asyncio
async def test_share_resource_tenant_principal_creates_grant(async_db_session):
    tenant, owner = await create_tenant_user(async_db_session, tenant_name="acl-tenant-share", username="owner-ts")

    service = ApiConnectorService(tenant_id=tenant.id, db_session=async_db_session)
    connector = await service.create_connector(
        owner_id=owner.id,
        name="org-readable",
        description=None,
        base_url="https://api.org-read.local",
        auth_type="none",
        auth_config={},
        rate_policy=RatePolicyDomain.from_raw({}),
        schema_source_type="openapi_upload",
        schema_source_url=None,
    )

    current_user = UserDTO(
        id=owner.id,
        username=owner.username,
        role=owner.role,
        tenant_id=tenant.id,
        tenant_name=tenant.name,
    )
    response = await share_resource(
        RESOURCE_TYPE_API_CONNECTOR,
        connector.id,
        AclShareRequest(principal_type=ACL_PRINCIPAL_TENANT, permission="read"),
        current_user=current_user,
        db=async_db_session,
    )

    assert response.principal_type == ACL_PRINCIPAL_TENANT
    assert response.shared_with_user_id is None
    grant = (
        await async_db_session.execute(
            select(AclGrant).where(
                AclGrant.tenant_id == tenant.id,
                AclGrant.resource_id == connector.id,
                AclGrant.principal_type == ACL_PRINCIPAL_TENANT,
            )
        )
    ).scalar_one()
    assert grant.principal_id == acl_tenant_principal_id(tenant.id)


@pytest.mark.asyncio
async def test_list_resource_shares_includes_tenant_row(async_db_session):
    tenant, owner = await create_tenant_user(async_db_session, tenant_name="acl-tenant-list", username="owner-tl")

    connector = ApiConnector(
        tenant_id=tenant.id,
        owner_id=owner.id,
        name="listed-connector",
        description=None,
        base_url="https://api.list.local",
        auth_type="none",
        auth_config={},
        rate_policy={},
        schema_source_type="openapi_upload",
        schema_source_url=None,
        status="active",
    )
    async_db_session.add(connector)
    await async_db_session.commit()
    await async_db_session.refresh(connector)

    current_user = UserDTO(
        id=owner.id,
        username=owner.username,
        role=owner.role,
        tenant_id=tenant.id,
        tenant_name=tenant.name,
    )
    await share_resource(
        RESOURCE_TYPE_API_CONNECTOR,
        connector.id,
        AclShareRequest(principal_type=ACL_PRINCIPAL_TENANT, permission="read"),
        current_user=current_user,
        db=async_db_session,
    )

    listed = await list_resource_shares(
        RESOURCE_TYPE_API_CONNECTOR,
        connector.id,
        current_user=current_user,
        db=async_db_session,
    )
    assert len(listed.shares) == 1
    assert listed.shares[0].principal_type == ACL_PRINCIPAL_TENANT
    assert listed.owner_user_id == owner.id
    assert listed.owner_username == owner.username


@pytest.mark.asyncio
async def test_revoke_tenant_share_removes_grant(async_db_session):
    tenant, owner = await create_tenant_user(async_db_session, tenant_name="acl-tenant-revoke", username="owner-tr")

    connector = ApiConnector(
        tenant_id=tenant.id,
        owner_id=owner.id,
        name="revoke-connector",
        description=None,
        base_url="https://api.revoke.local",
        auth_type="none",
        auth_config={},
        rate_policy={},
        schema_source_type="openapi_upload",
        schema_source_url=None,
        status="active",
    )
    async_db_session.add(connector)
    await async_db_session.commit()
    await async_db_session.refresh(connector)

    current_user = UserDTO(
        id=owner.id,
        username=owner.username,
        role=owner.role,
        tenant_id=tenant.id,
        tenant_name=tenant.name,
    )
    await share_resource(
        RESOURCE_TYPE_API_CONNECTOR,
        connector.id,
        AclShareRequest(principal_type=ACL_PRINCIPAL_TENANT, permission="read"),
        current_user=current_user,
        db=async_db_session,
    )

    await revoke_tenant_share(
        RESOURCE_TYPE_API_CONNECTOR,
        connector.id,
        current_user=current_user,
        db=async_db_session,
    )

    grants = (await async_db_session.execute(select(AclGrant))).scalars().all()
    assert grants == []


def test_acl_share_request_rejects_user_id_with_tenant_principal():
    with pytest.raises(ValidationError):
        AclShareRequest(principal_type=ACL_PRINCIPAL_TENANT, user_id=1, permission="read")


@pytest.mark.asyncio
async def test_tenant_grantee_can_list_shares_without_manage(async_db_session):
    tenant, owner = await create_tenant_user(async_db_session, tenant_name="acl-tenant-grantee", username="owner-gr")
    grantee = User(
        username="grantee_viewer",
        email=None,
        hashed_password="hashed",
        role="viewer",
        tenant_id=tenant.id,
    )
    async_db_session.add(grantee)
    await async_db_session.commit()
    await async_db_session.refresh(grantee)

    connector = ApiConnector(
        tenant_id=tenant.id,
        owner_id=owner.id,
        name="tenant-shared-connector",
        description=None,
        base_url="https://api.grantee.local",
        auth_type="none",
        auth_config={},
        rate_policy={},
        schema_source_type="openapi_upload",
        schema_source_url=None,
        status="active",
    )
    async_db_session.add(connector)
    await async_db_session.commit()
    await async_db_session.refresh(connector)

    owner_user = UserDTO(
        id=owner.id,
        username=owner.username,
        role=owner.role,
        tenant_id=tenant.id,
        tenant_name=tenant.name,
    )
    await share_resource(
        RESOURCE_TYPE_API_CONNECTOR,
        connector.id,
        AclShareRequest(principal_type=ACL_PRINCIPAL_TENANT, permission="read"),
        current_user=owner_user,
        db=async_db_session,
    )

    grantee_user = UserDTO(
        id=grantee.id,
        username=grantee.username,
        role=grantee.role,
        tenant_id=tenant.id,
        tenant_name=tenant.name,
    )
    listed = await list_resource_shares(
        RESOURCE_TYPE_API_CONNECTOR,
        connector.id,
        current_user=grantee_user,
        db=async_db_session,
    )

    assert listed.can_manage is False
    assert len(listed.shares) == 1
    assert listed.shares[0].principal_type == ACL_PRINCIPAL_TENANT