"""Backfill missing liveapp_job environment fields and notify tenant admins (DAI-31)."""

from __future__ import annotations

from sqlalchemy import select

from apps.shared.audit_event.event_types import TenantAuditEventType
from apps.shared.audit_event.recorder import OUTCOME_SUCCESS, TenantAuditRecorder
from apps.shared.infra.db.models import ScheduledTask, User
from apps.shared.infra.db.session import app_db_session
from apps.shared.notification import NotificationEvent, NotificationService
from apps.shared.tasks.domain import TASK_TYPE_LIVEAPP_JOB, TaskExecutionContext
from apps.shared.tasks.liveapp_job_policy import liveapp_job_environment_unset
from apps.shared.tasks.system.handler_result import SystemTaskHandlerResult, system_task_success


async def backfill_liveapp_job_environments(*, task_context: TaskExecutionContext) -> SystemTaskHandlerResult:
    """Grandfather liveapp_job rows missing environment=prod persistence + audit."""
    tenant_id = task_context["tenant_id"]

    async with app_db_session() as session:
        stmt = select(ScheduledTask).where(
            ScheduledTask.tenant_id == tenant_id,
            ScheduledTask.task_type == TASK_TYPE_LIVEAPP_JOB,
        )
        tasks = list((await session.execute(stmt)).scalars().all())

        backfilled_ids: list[int] = []
        recorder = TenantAuditRecorder(session, tenant_id=tenant_id)

        for task in tasks:
            config = dict(task.task_config or {})
            if not liveapp_job_environment_unset(config):
                continue

            config["environment"] = "prod"
            task.task_config = config
            await session.flush()

            await recorder.record(
                event_type=TenantAuditEventType.SCHEDULED_TASK_LIVEAPP_JOB_ENVIRONMENT_GRANDFATHER.value,
                outcome=OUTCOME_SUCCESS,
                actor_user_id=None,
                actor_type="system",
                resource_type="scheduled_task",
                resource_id=str(task.id),
                payload={"task_id": task.id, "environment": "prod"},
            )
            backfilled_ids.append(task.id)

        if backfilled_ids:
            await recorder.record(
                event_type=TenantAuditEventType.SCHEDULED_TASK_LIVEAPP_JOB_GRANDFATHER_SUMMARY.value,
                outcome=OUTCOME_SUCCESS,
                actor_user_id=None,
                actor_type="system",
                resource_type="scheduled_task",
                resource_id="batch",
                payload={"task_ids": backfilled_ids, "count": len(backfilled_ids)},
            )
            await _notify_tenant_admins(session, tenant_id=tenant_id, task_ids=backfilled_ids)

        await session.commit()

    return system_task_success(backfilled_count=len(backfilled_ids), task_ids=backfilled_ids)


async def _notify_tenant_admins(session, *, tenant_id: int, task_ids: list[int]) -> None:
    admin_stmt = select(User).where(
        User.tenant_id == tenant_id,
        User.role == "admin",
        User.status == "active",
    )
    admins = list((await session.execute(admin_stmt)).scalars().all())
    if not admins:
        return

    notification_service = NotificationService(session)
    title = "LiveApp job environment grandfather summary"
    payload = {
        "task_ids": task_ids,
        "message": "Historical liveapp_job tasks without environment were backfilled as prod.",
    }
    for admin in admins:
        event = NotificationEvent(
            tenant_id=tenant_id,
            user_id=admin.id,
            event_type="scheduled_task.liveapp_job.grandfather_summary",
            title=title,
            payload=payload,
        )
        await notification_service.dispatch_event(event)
