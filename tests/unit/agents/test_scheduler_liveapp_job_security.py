"""Integration-style tests for liveapp_job schedule_task access control."""

from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from apps.shared.common.exceptions import ValidationError
from apps.tenant_app_service.agents.tools.scheduler import schedule_task, update_scheduled_task
from apps.tenant_app_service.agents.tools.tool_result import ToolResultStatus


class _FakeSessionContext:
    async def __aenter__(self):
        return object()

    async def __aexit__(self, exc_type, exc, tb):
        return False


def _future_task_result():
    return SimpleNamespace(
        task=SimpleNamespace(
            id=99,
            name="job",
            task_type="liveapp_job",
            schedule_type="once",
            schedule_spec={"run_at": "2026-12-06T00:00:00Z"},
            next_run_at=None,
            status="pending",
        ),
        artifact=SimpleNamespace(model_dump=lambda: {"kind": "scheduled_task"}),
    )


@pytest.mark.asyncio
async def test_schedule_liveapp_job_denied_without_app_access(monkeypatch, runnable_config):
    create_mock = AsyncMock(return_value=_future_task_result())
    monkeypatch.setattr(
        "apps.tenant_app_service.agents.tools.scheduler.app_db_session",
        lambda: _FakeSessionContext(),
    )
    monkeypatch.setattr(
        "apps.tenant_app_service.agents.tools.scheduler.ScheduledTaskService.create_task_with_artifact",
        create_mock,
    )
    monkeypatch.setattr(
        "apps.tenant_app_service.agents.tools.scheduler.tool_rbac_denied",
        AsyncMock(return_value=None),
    )

    async def _deny_app_access(db_session, *, tenant_id, actor, task_config):
        raise ValidationError("Live app access denied", details={"code": "APP_ACCESS_DENIED"})

    monkeypatch.setattr(
        "apps.tenant_app_service.agents.tools.scheduler.preflight_liveapp_job_task_config",
        _deny_app_access,
    )

    result = await schedule_task.ainvoke(
        {
            "task_description": "nightly sync",
            "schedule_type": "once",
            "schedule_spec": "+2h",
            "task_type": "liveapp_job",
            "task_config": {
                "app_id": 999999,
                "job_name": "sync",
                "entrypoint": "jobs/sync.py",
                "environment": "dev",
            },
        },
        config=runnable_config,
    )

    assert result.status == ToolResultStatus.ERROR
    assert result.error is not None
    assert result.error.code == "LIVEAPP_JOB_ACCESS_DENIED"
    create_mock.assert_not_awaited()


@pytest.mark.asyncio
async def test_update_scheduled_task_rejects_injected_entrypoint(monkeypatch, runnable_config):
    existing_task = SimpleNamespace(
        id=5,
        task_type="liveapp_job",
        task_config={
            "app_id": 1,
            "job_name": "sync",
            "entrypoint": "jobs/sync.py",
            "environment": "dev",
        },
        schedule_type="once",
        schedule_spec={"run_at": "2026-12-06T00:00:00Z"},
        next_run_at=None,
        name="sync",
    )

    class _FakeService:
        def __init__(self, *args, **kwargs):
            pass

        @classmethod
        def create(cls, **kwargs):
            return cls()

        async def get_task_for_actor(self, **kwargs):
            return existing_task

        async def update_task_for_actor(self, **kwargs):
            return existing_task

    monkeypatch.setattr(
        "apps.tenant_app_service.agents.tools.scheduler.app_db_session",
        lambda: _FakeSessionContext(),
    )
    monkeypatch.setattr("apps.tenant_app_service.agents.tools.scheduler.ScheduledTaskService", _FakeService)

    async def _validate_ok(db_session, *, tenant_id, actor, task_config):
        from apps.shared.tasks.sandbox_task_validation import normalize_liveapp_job_task_config

        return normalize_liveapp_job_task_config(task_config)

    monkeypatch.setattr(
        "apps.tenant_app_service.agents.tools.scheduler.preflight_liveapp_job_task_config",
        _validate_ok,
    )

    result = await update_scheduled_task.ainvoke(
        {
            "task_id": 5,
            "task_config": {"entrypoint": "jobs/sync.py; id"},
        },
        config=runnable_config,
    )

    assert result.status == ToolResultStatus.ERROR
    assert result.error is not None
    assert result.error.code == "SCHEDULE_VALIDATION_ERROR"