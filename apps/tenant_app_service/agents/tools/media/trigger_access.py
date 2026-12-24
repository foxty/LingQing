"""Run-scoped attachment access for agent media tools."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from functools import partial
from uuid import UUID

from langchain_core.runnables import RunnableConfig
from sqlalchemy.ext.asyncio import AsyncSession

from apps.shared.infra.db.session import app_db_session
from apps.shared.media_processing.authorized_ref import AuthorizedMediaRef
from apps.tenant_app_service.agents.domain import AgentRuntimeContext
from apps.tenant_app_service.agents.ports.run_scope import AgentRunScope
from apps.tenant_app_service.agents.ports.trigger_media import TriggerMediaReference


@dataclass(frozen=True)
class TriggerMedia:
    media_id: str
    kind: str
    mime_type: str
    filename: str
    size_bytes: int
    pinned_message_id: str | None
    read: Callable[[], Awaitable[bytes]] = field(repr=False)
    access: AuthorizedMediaRef = field(repr=False)


def grant_processing_access(tenant_id: int, thread_id: str, media_id: str) -> AuthorizedMediaRef:
    return AuthorizedMediaRef(tenant_id, thread_id, media_id)


def trusted_trigger_id(config: RunnableConfig, runtime: AgentRuntimeContext) -> str | None:
    configured = (config.get("configurable") or {}).get("trigger_message_id")
    if runtime.trigger_message_id and configured and runtime.trigger_message_id != configured:
        return None
    selected = runtime.trigger_message_id or configured
    return selected if isinstance(selected, str) and 0 < len(selected) <= 255 else None


def admitted_agent_run(config: RunnableConfig, runtime: AgentRuntimeContext) -> bool:
    """True when media tools run inside a wired agent run (thread scope does not use trigger_message_id)."""
    if not runtime.thread_id or runtime.user.user_id <= 0 or runtime.tenant.tenant_id != runtime.user.tenant_id:
        return False
    configurable = config.get("configurable") or {}
    run_id = configurable.get("run_id")
    port = configurable.get("agent_run_port")
    load_references = getattr(port, "load_thread_media_references", None)
    return isinstance(run_id, str) and bool(run_id) and callable(load_references)


async def load_thread_pinned_media(
    config: RunnableConfig, runtime: AgentRuntimeContext, *, media_id: UUID | None = None
) -> list[TriggerMedia]:
    """Agent-accessible attachments: current user's pinned media in this thread."""
    if not admitted_agent_run(config, runtime):
        return []

    configurable = config.get("configurable") or {}
    run_id = str(configurable["run_id"])
    port = configurable["agent_run_port"]
    load_references = port.load_thread_media_references
    scope = AgentRunScope(runtime.tenant.tenant_id, runtime.thread_id, run_id, runtime.agent_id)
    references = await load_references(scope, user_id=runtime.user.user_id)
    parts = [part for part in references if media_id is None or part.media_id == media_id]
    if not parts:
        return []
    db = configurable.get("db_session")
    if db is not None:
        return await _load_thread_pinned_parts(db, runtime, parts)
    async with app_db_session() as db:
        return await _load_thread_pinned_parts(db, runtime, parts)


async def _load_thread_pinned_parts(
    db: AsyncSession,
    runtime: AgentRuntimeContext,
    parts: list[TriggerMediaReference],
) -> list[TriggerMedia]:
    from apps.shared.media_processing.service import MediaProcessingService

    service = MediaProcessingService(db)
    authorized: list[TriggerMedia] = []
    seen: set[str] = set()
    for part in parts:
        media_id = str(part.media_id)
        if media_id in seen:
            continue
        asset = await service.get(runtime.tenant.tenant_id, runtime.thread_id, media_id)
        if (
            asset is None
            or asset.pinned_message_id is None
            or asset.kind != part.kind
            or asset.created_by != runtime.user.user_id
        ):
            continue
        seen.add(media_id)
        access = grant_processing_access(runtime.tenant.tenant_id, runtime.thread_id, media_id)
        authorized.append(
            TriggerMedia(
                media_id,
                asset.kind,
                asset.mime_type,
                asset.filename,
                asset.size_bytes,
                asset.pinned_message_id,
                partial(service.read, asset),
                access,
            )
        )
    return authorized
