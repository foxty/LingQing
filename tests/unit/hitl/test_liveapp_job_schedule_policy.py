"""Tests for liveapp_job schedule HITL policy."""

import pytest
from langchain_core.runnables import RunnableConfig

from apps.tenant_app_service.agents.ports.tool_hitl import HITL_ACTION_ALLOW, HITL_ACTION_REQUIRE_HITL, ToolHitlDecision
from types import SimpleNamespace

from apps.tenant_app_service.hitl.liveapp_job_schedule_policy import (
    _merged_liveapp_update_targets_prod,
    _schedule_task_targets_prod,
    augment_scheduled_task_hitl_decision,
)


def test_schedule_task_dev_skips_prod_hitl():
    assert _schedule_task_targets_prod(
        {
            "task_type": "liveapp_job",
            "task_config": {"environment": "dev", "app_id": 1, "job_name": "j", "entrypoint": "jobs/x.py"},
        }
    ) is False


def test_schedule_task_prod_requires_hitl():
    assert _schedule_task_targets_prod(
        {
            "task_type": "liveapp_job",
            "task_config": {"environment": "prod", "app_id": 1, "job_name": "j", "entrypoint": "jobs/x.py"},
        }
    ) is True


@pytest.mark.asyncio
async def test_augment_upgrades_prod_schedule_to_hitl():
    base = ToolHitlDecision(action=HITL_ACTION_ALLOW, reason="allowed")
    result = await augment_scheduled_task_hitl_decision(
        base,
        tool_name="schedule_task",
        tool_args={
            "task_type": "liveapp_job",
            "task_config": {"environment": "prod", "app_id": 1, "job_name": "j", "entrypoint": "jobs/x.py"},
        },
        tenant_id=1,
        config=RunnableConfig(),
    )
    assert result.action == HITL_ACTION_REQUIRE_HITL


def test_grandfather_prod_task_cron_update_requires_hitl():
    task = SimpleNamespace(
        task_type="liveapp_job",
        task_config={"app_id": 1, "job_name": "j", "entrypoint": "jobs/x.py"},
    )
    assert (
        _merged_liveapp_update_targets_prod(
            task,
            {"task_id": 9, "schedule_spec": "0 8 * * *"},
        )
        is True
    )


def test_dev_task_schedule_change_skips_prod_hitl():
    task = SimpleNamespace(
        task_type="liveapp_job",
        task_config={
            "app_id": 1,
            "job_name": "j",
            "entrypoint": "jobs/x.py",
            "environment": "dev",
        },
    )
    assert (
        _merged_liveapp_update_targets_prod(
            task,
            {"task_id": 9, "schedule_spec": "0 8 * * *"},
        )
        is False
    )