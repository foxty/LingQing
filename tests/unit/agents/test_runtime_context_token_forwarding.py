from unittest.mock import AsyncMock, patch

import pytest

from apps.shared.schemas.user import UserDTO
from apps.tenant_app_service.chat.runtime_context_builders import create_agent_runtime_user_context


@pytest.mark.asyncio
async def test_create_agent_runtime_user_context_accepts_access_token():
    user = UserDTO(
        id=7,
        username="u",
        role="admin",
        tenant_id=42,
        tenant_name="T",
        timezone_iana="UTC",
    )
    db = AsyncMock()
    with patch(
        "apps.tenant_app_service.auth.repository.UserRepository"
    ) as repo_cls:
        repo_cls.return_value.get_by_id_and_tenant = AsyncMock(return_value=None)
        runtime_user = await create_agent_runtime_user_context(db, tenant_id=42, user=user, access_token="jwt-token-123")
    assert runtime_user.access_token == "jwt-token-123"
    assert runtime_user.user_id == 7


@pytest.mark.asyncio
async def test_create_agent_runtime_user_context_without_token():
    user = UserDTO(
        id=7,
        username="u",
        role="admin",
        tenant_id=42,
        tenant_name="T",
    )
    db = AsyncMock()
    with patch(
        "apps.tenant_app_service.auth.repository.UserRepository"
    ) as repo_cls:
        repo_cls.return_value.get_by_id_and_tenant = AsyncMock(return_value=None)
        runtime_user = await create_agent_runtime_user_context(db, tenant_id=42, user=user)
    assert runtime_user.access_token is None