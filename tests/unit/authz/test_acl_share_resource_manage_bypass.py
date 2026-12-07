"""Unit tests for actor_has_resource_manage_bypass (acl_share_config)."""

from unittest.mock import AsyncMock

import pytest

from apps.shared.authz.acl_share_config import actor_has_resource_manage_bypass
from apps.shared.authz.ta_permissions import TenantAppPermissions
from apps.shared.common.domain.types import RESOURCE_TYPE_DASHBOARD


@pytest.mark.asyncio
async def test_resource_manage_bypass_tenant_admin(monkeypatch):
    db = AsyncMock()

    async def fake_role_has(_db, _tenant_id, _role, permission):
        return permission == TenantAppPermissions.TENANT_ADMIN

    monkeypatch.setattr(
        "apps.shared.authz.acl_share_config.role_has_permission",
        fake_role_has,
    )

    assert await actor_has_resource_manage_bypass(
        db,
        tenant_id=1,
        user_role="viewer",
        resource_type=RESOURCE_TYPE_DASHBOARD,
    )


@pytest.mark.asyncio
async def test_resource_manage_bypass_type_manage(monkeypatch):
    db = AsyncMock()
    seen: list[str] = []

    async def fake_role_has(_db, _tenant_id, _role, permission):
        seen.append(permission)
        return permission == TenantAppPermissions.DASHBOARDS_MANAGE

    monkeypatch.setattr(
        "apps.shared.authz.acl_share_config.role_has_permission",
        fake_role_has,
    )

    assert await actor_has_resource_manage_bypass(
        db,
        tenant_id=1,
        user_role="dashboard_admin",
        resource_type=RESOURCE_TYPE_DASHBOARD,
    )
    assert TenantAppPermissions.DASHBOARDS_MANAGE in seen


@pytest.mark.asyncio
async def test_resource_manage_bypass_ignores_deprecated_artifacts_manage(monkeypatch):
    db = AsyncMock()

    async def fake_role_has(_db, _tenant_id, _role, permission):
        return permission == TenantAppPermissions.ARTIFACTS_MANAGE

    monkeypatch.setattr(
        "apps.shared.authz.acl_share_config.role_has_permission",
        fake_role_has,
    )

    assert not await actor_has_resource_manage_bypass(
        db,
        tenant_id=1,
        user_role="legacy_role",
        resource_type=RESOURCE_TYPE_DASHBOARD,
    )


@pytest.mark.asyncio
async def test_resource_manage_bypass_denied_without_matching_permission(monkeypatch):
    db = AsyncMock()

    async def fake_role_has(_db, _tenant_id, _role, _permission):
        return False

    monkeypatch.setattr(
        "apps.shared.authz.acl_share_config.role_has_permission",
        fake_role_has,
    )

    assert not await actor_has_resource_manage_bypass(
        db,
        tenant_id=1,
        user_role="member",
        resource_type=RESOURCE_TYPE_DASHBOARD,
    )