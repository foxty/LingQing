"""Tests for liveapp_job environment grandfather backfill job."""

from unittest.mock import AsyncMock, MagicMock

import pytest

from apps.shared.tasks.system.jobs.liveapp_job_grandfather import backfill_liveapp_job_environments


@pytest.mark.asyncio
async def test_backfill_skips_tasks_that_already_have_environment(monkeypatch):
    task_with_env = MagicMock()
    task_with_env.id = 1
    task_with_env.task_config = {"app_id": 1, "job_name": "j", "entrypoint": "jobs/x.py", "environment": "prod"}

    session = AsyncMock()
    session.execute = AsyncMock(return_value=MagicMock(scalars=MagicMock(return_value=MagicMock(all=lambda: [task_with_env]))))
    session.flush = AsyncMock()
    session.commit = AsyncMock()

    class _SessionCtx:
        async def __aenter__(self):
            return session

        async def __aexit__(self, *_args):
            return False

    monkeypatch.setattr(
        "apps.shared.tasks.system.jobs.liveapp_job_grandfather.app_db_session",
        lambda: _SessionCtx(),
    )
    recorder = MagicMock()
    recorder.record = AsyncMock()
    monkeypatch.setattr(
        "apps.shared.tasks.system.jobs.liveapp_job_grandfather.TenantAuditRecorder",
        lambda *_args, **_kwargs: recorder,
    )

    result = await backfill_liveapp_job_environments(task_context={"tenant_id": 1, "task_id": 0, "user_id": None, "input_params": {}})

    assert result.data["backfilled_count"] == 0
    recorder.record.assert_not_called()


@pytest.mark.asyncio
async def test_backfill_is_idempotent_once_environment_persisted(monkeypatch):
    task = MagicMock()
    task.id = 42
    task.task_config = {"app_id": 1, "job_name": "j", "entrypoint": "jobs/x.py"}

    session = AsyncMock()
    session.execute = AsyncMock(return_value=MagicMock(scalars=MagicMock(return_value=MagicMock(all=lambda: [task]))))
    session.flush = AsyncMock()
    session.commit = AsyncMock()

    class _SessionCtx:
        async def __aenter__(self):
            return session

        async def __aexit__(self, *_args):
            return False

    monkeypatch.setattr(
        "apps.shared.tasks.system.jobs.liveapp_job_grandfather.app_db_session",
        lambda: _SessionCtx(),
    )
    recorder = MagicMock()
    recorder.record = AsyncMock()
    monkeypatch.setattr(
        "apps.shared.tasks.system.jobs.liveapp_job_grandfather.TenantAuditRecorder",
        lambda *_args, **_kwargs: recorder,
    )
    monkeypatch.setattr(
        "apps.shared.tasks.system.jobs.liveapp_job_grandfather._notify_tenant_admins",
        AsyncMock(),
    )

    first = await backfill_liveapp_job_environments(
        task_context={"tenant_id": 1, "task_id": 0, "user_id": None, "input_params": {}}
    )
    assert first.data["backfilled_count"] == 1
    task.task_config = {"app_id": 1, "job_name": "j", "entrypoint": "jobs/x.py", "environment": "prod"}
    recorder.record.reset_mock()

    second = await backfill_liveapp_job_environments(
        task_context={"tenant_id": 1, "task_id": 0, "user_id": None, "input_params": {}}
    )
    assert second.data["backfilled_count"] == 0
    recorder.record.assert_not_called()