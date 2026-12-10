"""Load tool host actions for a committed Slack turn (ingress composition)."""

from __future__ import annotations

from sqlalchemy.ext.asyncio import AsyncSession

from apps.shared.infra.db.session import app_db_session
from apps.shared.infra.logging import get_logger
from apps.tenant_app_service.agents.tools.tool_host_actions import (
    OpenUrlHostAction,
    collect_open_url_host_actions_from_kwargs,
)
from apps.tenant_app_service.chat.infrastructure.persistence.agent_run_message_repository import (
    AgentRunMessageRepository,
)

logger = get_logger(__name__)


def _tool_kwargs_from_run_rows(rows: list) -> list[dict | None]:
    return [row.additional_kwargs for row in rows if row.type == "tool"]


async def _load_open_url_host_actions(
    db: AsyncSession,
    session_id: str | None,
    *,
    run_id: str | None,
) -> list[OpenUrlHostAction]:
    repo = AgentRunMessageRepository(db)
    kwargs_list: list[dict | None] = []
    if session_id:
        rows = await repo.get_messages_by_session(session_id)
        kwargs_list = _tool_kwargs_from_run_rows(rows)
    actions = collect_open_url_host_actions_from_kwargs(kwargs_list)
    if actions:
        return actions
    if not run_id:
        return []
    run_rows = await repo.list_for_run(run_id)
    actions = collect_open_url_host_actions_from_kwargs(_tool_kwargs_from_run_rows(run_rows))
    if actions:
        logger.info(
            "Loaded Slack tool host actions from run_id=%s (session_id=%s had no tool actions)",
            run_id,
            session_id,
        )
    return actions


async def load_open_url_host_actions_for_turn(
    *,
    session_id: str | None,
    run_id: str | None,
) -> list[OpenUrlHostAction]:
    """Read committed tool messages for this turn (fresh DB session after chat complete)."""
    if not session_id and not run_id:
        return []
    async with app_db_session() as db:
        return await _load_open_url_host_actions(db, session_id, run_id=run_id)
