"""HITL policy for liveapp_job scheduled task create/update (DAI-31)."""

from __future__ import annotations

from typing import Any

from langchain_core.runnables import RunnableConfig

from apps.shared.common.domain.actor import ActorContext
from apps.shared.infra.db.session import app_db_session
from apps.shared.tasks.domain import TASK_TYPE_AGENT_RUN, TASK_TYPE_LIVEAPP_JOB
from apps.shared.tasks.liveapp_job_policy import liveapp_job_task_config_targets_prod
from apps.shared.tasks.service import ScheduledTaskService
from apps.tenant_app_service.agents.context import extract_runtime_context
from apps.tenant_app_service.agents.ports.tool_hitl import HITL_ACTION_REQUIRE_HITL, ToolHitlDecision


def _schedule_task_targets_prod(tool_args: dict[str, Any]) -> bool:
    task_type = tool_args.get("task_type", TASK_TYPE_AGENT_RUN)
    if task_type != TASK_TYPE_LIVEAPP_JOB:
        return False
    task_config = tool_args.get("task_config") or {}
    if not isinstance(task_config, dict):
        return False
    env = task_config.get("environment")
    return isinstance(env, str) and env.strip().lower() == "prod"


async def _update_scheduled_task_targets_prod(
    *,
    tenant_id: int,
    tool_args: dict[str, Any],
    config: RunnableConfig,
) -> bool:
    task_id = tool_args.get("task_id")
    if not isinstance(task_id, int) or task_id <= 0:
        return False

    runtime = extract_runtime_context(config)
    actor = ActorContext(
        tenant_id=tenant_id,
        user_id=runtime.user.user_id,
        user_role=runtime.user.role,
    )

    configured_db = config.get("configurable", {}).get("db_session")
    if configured_db is not None:
        service = ScheduledTaskService.create(tenant_id=tenant_id, db_session=configured_db)
        task = await service.get_task_for_actor(task_id=task_id, actor=actor)
        return _merged_liveapp_update_targets_prod(task, tool_args)

    async with app_db_session() as db_session:
        service = ScheduledTaskService.create(tenant_id=tenant_id, db_session=db_session)
        task = await service.get_task_for_actor(task_id=task_id, actor=actor)
        return _merged_liveapp_update_targets_prod(task, tool_args)


def _merged_liveapp_update_targets_prod(task, tool_args: dict[str, Any]) -> bool:
    effective_type = tool_args.get("task_type") or task.task_type
    if effective_type != TASK_TYPE_LIVEAPP_JOB:
        return False
    current = dict(task.task_config or {})
    merged = dict(current)
    patch = tool_args.get("task_config")
    if isinstance(patch, dict):
        merged.update(patch)
    return liveapp_job_task_config_targets_prod(merged) or liveapp_job_task_config_targets_prod(current)


async def augment_scheduled_task_hitl_decision(
    base_decision: ToolHitlDecision,
    *,
    tool_name: str,
    tool_args: dict[str, Any],
    tenant_id: int,
    config: RunnableConfig,
) -> ToolHitlDecision:
    """Layer prod liveapp_job rules on top of static tool HITL config (e.g. cancel)."""
    if base_decision.action == HITL_ACTION_REQUIRE_HITL:
        return base_decision

    needs_hitl = False
    if tool_name == "schedule_task":
        needs_hitl = _schedule_task_targets_prod(tool_args)
    elif tool_name == "update_scheduled_task":
        needs_hitl = await _update_scheduled_task_targets_prod(
            tenant_id=tenant_id,
            tool_args=tool_args,
            config=config,
        )

    if not needs_hitl:
        return base_decision

    return ToolHitlDecision(
        action=HITL_ACTION_REQUIRE_HITL,
        reason="liveapp_job prod schedule changes require human approval",
        risk_level="high",
    )
