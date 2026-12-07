"""Map chat/API types to agent runtime domain (outer layer)."""

from __future__ import annotations

from sqlalchemy.ext.asyncio import AsyncSession

from apps.shared.schemas.user import UserDTO
from apps.tenant_app_service.agents.domain import AgentUserContext


async def create_agent_runtime_user_context(
    db: AsyncSession,
    *,
    tenant_id: int,
    user: UserDTO,
    access_token: str | None = None,
) -> AgentUserContext:
    """Build runtime user context, loading email and ``preferences.agent_context`` from DB."""
    email: str | None = None
    bio: str | None = None
    agent_instructions: str | None = None

    from apps.tenant_app_service.auth.adapters import db_user_to_domain
    from apps.tenant_app_service.auth.repository import UserRepository

    row = await UserRepository(db).get_by_id_and_tenant(user.id, tenant_id)
    if row is not None:
        domain = db_user_to_domain(row)
        email = domain.email
        ac = domain.preferences.agent_context
        if ac is not None:
            bio = ac.bio
            agent_instructions = ac.agent_instructions

    return AgentUserContext(
        user_id=user.id,
        username=user.username,
        role=user.role,
        tenant_id=user.tenant_id,
        tenant_name=user.tenant_name,
        timezone_iana=user.timezone_iana,
        email=email,
        bio=bio,
        agent_instructions=agent_instructions,
        access_token=access_token,
    )
