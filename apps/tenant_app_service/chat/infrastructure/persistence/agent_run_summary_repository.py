"""Persistence for in-run agent summaries."""

from datetime import UTC, datetime
from typing import cast

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from apps.shared.infra.db.models import AgentRunSummary
from apps.shared.infra.logging import get_logger
from apps.tenant_app_service.agents.context.compact.in_run_compact_meta import (
    InRunCompactEvent,
    InRunCompactManifest,
    merge_compact_meta,
)

logger = get_logger(__name__)


class AgentRunSummaryRepository:
    """Tenant-scoped access to ``agent_run_summaries``."""

    def __init__(self, db: AsyncSession):
        self.db = db

    async def get_for_run(self, tenant_id: int, run_id: str) -> AgentRunSummary | None:
        result = await self.db.execute(
            select(AgentRunSummary).where(
                AgentRunSummary.tenant_id == tenant_id,
                AgentRunSummary.run_id == run_id,
            )
        )
        return result.scalar_one_or_none()

    async def upsert(
        self,
        *,
        tenant_id: int,
        thread_id: str,
        run_id: str,
        summary_text: str,
        cutoff_message_id: str | None,
        through_agent_run_message_id: int | None,
        compact_event: InRunCompactEvent | None = None,
    ) -> AgentRunSummary:
        existing = await self.get_for_run(tenant_id, run_id)
        now = datetime.now(UTC)
        compact_meta: InRunCompactManifest | None = None
        if compact_event is not None:
            prior = (
                cast(InRunCompactManifest, existing.compact_meta)
                if existing is not None and existing.compact_meta is not None
                else None
            )
            compact_meta = merge_compact_meta(prior, compact_event)
        if existing is not None:
            existing.summary_text = summary_text
            existing.cutoff_message_id = cutoff_message_id
            existing.through_agent_run_message_id = through_agent_run_message_id
            if compact_meta is not None:
                existing.compact_meta = compact_meta
            existing.updated_at = now
            await self.db.flush()
            return existing

        row = AgentRunSummary(
            tenant_id=tenant_id,
            thread_id=thread_id,
            run_id=run_id,
            summary_text=summary_text,
            cutoff_message_id=cutoff_message_id,
            through_agent_run_message_id=through_agent_run_message_id,
            compact_meta=compact_meta,
            created_at=now,
            updated_at=now,
        )
        self.db.add(row)
        await self.db.flush()
        logger.debug("Upserted agent run summary for run %s", run_id)
        return row
