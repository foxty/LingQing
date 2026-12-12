"""Chat adapter implementing :class:`UserMemoryPort`."""

from __future__ import annotations

from apps.shared.infra.db import session
from apps.tenant_app_service.user_memory.services import UserMemoryService


class ChatUserMemoryAdapter:
    """Loads per-user learned memory for the ephemeral system prompt."""

    def __init__(self, tenant_id: int) -> None:
        self._tenant_id = tenant_id

    async def render_learned_memory_for_prompt(
        self,
        tenant_id: int,
        user_id: int,
        *,
        budget_tokens: int | None = None,
    ) -> str:
        if tenant_id != self._tenant_id:
            return ""
        async with session.app_db_session() as db:
            return await UserMemoryService(db, tenant_id).render_prompt_markdown(user_id, budget_tokens=budget_tokens)


def chat_user_memory_adapter(tenant_id: int) -> ChatUserMemoryAdapter:
    return ChatUserMemoryAdapter(tenant_id)
