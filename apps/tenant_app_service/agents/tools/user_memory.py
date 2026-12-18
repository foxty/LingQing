"""Explicit remember / forget tool for durable user memory."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Literal

from langchain_core.runnables import RunnableConfig
from langchain_core.tools import tool

from apps.shared.common.domain.memory import MemoryEvidenceScope, MemoryKind
from apps.shared.infra.db import session
from apps.shared.infra.logging import get_logger
from apps.tenant_app_service.agents.context import extract_runtime_context
from apps.tenant_app_service.agents.tools.tool_result import ToolResult
from apps.tenant_app_service.user_memory.domain import (
    AddMemory,
    InvalidateMemory,
    MemorySource,
    SupersedeMemory,
)
from apps.tenant_app_service.user_memory.services import UserMemoryService

logger = get_logger(__name__)


@tool
async def manage_user_memory(
    action: Literal["add", "supersede", "invalidate", "delete"],
    reason: str,
    config: RunnableConfig,
    *,
    content: str | None = None,
    kind: Literal["preference", "fact", "guardrail", "playbook", "anti_pattern"] | None = None,
    target_id: int | None = None,
) -> ToolResult:
    """Remember, update, or forget durable user context across threads.

    Use add for new standing preferences/facts. Use supersede to replace an existing memory by id.
    Use invalidate when a memory is no longer true but might return later. Use delete to forget permanently
    (profile-equivalent). Do not confirm success until this tool returns success.
    """
    runtime = extract_runtime_context(config)
    user_id = runtime.user.user_id
    if user_id is None or user_id <= 0:
        return ToolResult.error_result("User memory is only available for signed-in tenant members.")

    configurable = config.get("configurable") or {}
    trigger_id = configurable.get("trigger_message_id")
    run_id = configurable.get("run_id")
    if not trigger_id:
        return ToolResult.error_result(
            "Memory changes require an active chat turn (missing trigger_message_id). "
            "Retry from the main conversation turn, not a background or headless invoke."
        )

    evidence_at = datetime.now(UTC)
    source = MemorySource(
        thread_id=runtime.thread_id,
        run_id=run_id,
        trigger_message_id=str(trigger_id),
        evidence_at=evidence_at,
        user_corrected=True,
        extractor_version=4,
    )

    async with session.app_db_session() as db:
        service = UserMemoryService(db, runtime.tenant.tenant_id)
        if action == "delete":
            if target_id is None:
                return ToolResult.error_result("target_id is required for delete.")
            row = await service.get_active_memory(user_id, target_id)
            if row is None:
                return ToolResult.error_result("Memory not found.")
            if row.protected:
                return ToolResult.error_result("Protected memories can only be changed in the user profile.")
            ok = await service.delete_item(user_id, target_id)
            if not ok:
                return ToolResult.error_result("Memory could not be deleted.")
            await db.commit()
            return ToolResult.success(f"Deleted memory {target_id}.")

        if action == "add":
            if not content or not kind:
                return ToolResult.error_result("content and kind are required for add.")
            change = AddMemory(
                evidence_turn=1,
                evidence_scope=MemoryEvidenceScope.EXPLICIT_DURABLE,
                confidence=1.0,
                kind=MemoryKind(kind),
                content=content.strip(),
            )
        elif action == "supersede":
            if target_id is None or not content or not kind:
                return ToolResult.error_result("target_id, content, and kind are required for supersede.")
            row = await service.get_active_memory(user_id, target_id)
            if row is not None and row.protected:
                return ToolResult.error_result("Protected memories can only be changed in the user profile.")
            change = SupersedeMemory(
                evidence_turn=1,
                evidence_scope=MemoryEvidenceScope.EXPLICIT_DURABLE,
                confidence=1.0,
                target_id=target_id,
                kind=MemoryKind(kind),
                content=content.strip(),
            )
        elif action == "invalidate":
            if target_id is None:
                return ToolResult.error_result("target_id is required for invalidate.")
            row = await service.get_active_memory(user_id, target_id)
            if row is not None and row.protected:
                return ToolResult.error_result("Protected memories can only be changed in the user profile.")
            change = InvalidateMemory(
                evidence_turn=1,
                evidence_scope=MemoryEvidenceScope.EXPLICIT_DURABLE,
                confidence=1.0,
                target_id=target_id,
            )
        else:
            return ToolResult.error_result(f"Unsupported action: {action}")

        stats = await service.apply_explicit_memory_change(user_id, change, source=source)
        if stats.applied == 0:
            reason_key = next(iter(stats.skipped), "rejected")
            await db.rollback()
            return ToolResult.error_result(f"Memory change rejected ({reason_key}).")
        await db.commit()
        logger.info(
            "Explicit user memory %s for user %s thread %s: %s",
            action,
            user_id,
            runtime.thread_id,
            stats.log_line(),
        )
        return ToolResult.success(f"Memory {action} succeeded. {reason}")
