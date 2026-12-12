"""Port for loading per-user learned memory into the agent prompt."""

from __future__ import annotations

from typing import Protocol, runtime_checkable


@runtime_checkable
class UserMemoryPort(Protocol):
    async def render_learned_memory_for_prompt(
        self,
        tenant_id: int,
        user_id: int,
        *,
        budget_tokens: int | None = None,
    ) -> str:
        """Return markdown for the user_learned_memory system block, or empty string."""
