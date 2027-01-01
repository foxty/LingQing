"""Scheduled cleanup for expired and thread-deleted chat attachments."""

from apps.shared.media_processing.cleanup import cleanup_media_assets
from apps.shared.tasks.domain import TaskExecutionContext
from apps.shared.tasks.system.handler_result import SystemTaskHandlerResult, system_task_success


async def cleanup_chat_media(*, task_context: TaskExecutionContext) -> SystemTaskHandlerResult:
    removed = await cleanup_media_assets(tenant_id=task_context["tenant_id"])
    return system_task_success(message=f"Purged {removed} chat attachments", details={"removed": removed})
