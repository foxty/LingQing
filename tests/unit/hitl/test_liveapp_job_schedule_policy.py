"""Tests for liveapp_job schedule HITL policy."""

from types import SimpleNamespace

import pytest
from langchain_core.runnables import RunnableConfig

from apps.tenant_app_service.agents.ports.tool_hitl import HITL_ACTION_ALLOW, HITL_ACTION_REQUIRE_HITL, ToolHitlDecision
from apps.tenant_app_service.hitl import liveapp_job_schedule_policy as policy
from apps.tenant_app_service.hitl.liveapp_job_schedule_policy import (
    _merged_liveapp_update_targets_prod,
    _schedule_task_targets_prod,
    augment_scheduled_task_hitl_decision,
)

_LIVEAPP_BASE = {"app_id": 1, "job_name": "j", "entrypoint": "jobs/x.py"}


def test_schedule_task_dev_skips_prod_hitl():
    assert _schedule_task_targets_prod(
        {
            "task_type": "liveapp_job",
            "task_config": {**_LIVEAPP_BASE, "environment": "dev"},
        }
    ) is False


def test_schedule_task_prod_requires_hitl():
    assert _schedule_task_targets_prod(
        {
            "task_type": "liveapp_job",
            "task_config": {**_LIVEAPP_BASE, "environment": "prod"},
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
            "task_config": {**_LIVEAPP_BASE, "environment": "prod"},
        },
        tenant_id=1,
        config=RunnableConfig(),
    )
    assert result.action == HITL_ACTION_REQUIRE_HITL


def test_grandfather_prod_task_cron_update_requires_hitl():
    task = SimpleNamespace(
        task_type="liveapp_job",
        task_config=dict(_LIVEAPP_BASE),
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
        task_config={**_LIVEAPP_BASE, "environment": "dev"},
    )
    assert (
        _merged_liveapp_update_targets_prod(
            task,
            {"task_id": 9, "schedule_spec": "0 8 * * *"},
        )
        is False
    )


def test_prod_task_downgrade_to_dev_still_requires_hitl():
    task = SimpleNamespace(
        task_type="liveapp_job",
        task_config={**_LIVEAPP_BASE, "environment": "prod"},
    )
    assert _merged_liveapp_update_targets_prod(
        task,
        {"task_id": 9, "task_config": {"environment": "dev"}},
    )


def test_prod_task_downgrade_with_entrypoint_swap_still_requires_hitl():
    task = SimpleNamespace(
        task_type="liveapp_job",
        task_config={**_LIVEAPP_BASE, "environment": "prod"},
    )
    assert _merged_liveapp_update_targets_prod(
        task,
        {
            "task_id": 9,
            "task_config": {"environment": "dev", "entrypoint": "jobs/evil.py"},
        },
    )


def test_grandfather_task_downgrade_to_dev_still_requires_hitl():
    task = SimpleNamespace(
        task_type="liveapp_job",
        task_config=dict(_LIVEAPP_BASE),
    )
    assert _merged_liveapp_update_targets_prod(
        task,
        {"task_id": 9, "task_config": {"environment": "dev"}},
    )


def test_dev_task_upgrade_to_prod_requires_hitl():
    task = SimpleNamespace(
        task_type="liveapp_job",
        task_config={**_LIVEAPP_BASE, "environment": "dev"},
    )
    assert _merged_liveapp_update_targets_prod(
        task,
        {"task_id": 9, "task_config": {"environment": "prod"}},
    )


def test_dev_task_rename_only_skips_hitl():
    task = SimpleNamespace(
        task_type="liveapp_job",
        task_config={**_LIVEAPP_BASE, "environment": "dev"},
    )
    assert (
        _merged_liveapp_update_targets_prod(
            task,
            {"task_id": 9, "task_config": {"job_name": "renamed"}},
        )
        is False
    )


@pytest.mark.asyncio
async def test_augment_update_prod_downgrade_requires_hitl(monkeypatch):
    task = SimpleNamespace(
        task_type="liveapp_job",
        task_config={**_LIVEAPP_BASE, "environment": "prod"},
    )

    async def _fake_update(*, tenant_id, tool_args, config):
        return _merged_liveapp_update_targets_prod(task, tool_args)

    monkeypatch.setattr(policy, "_update_scheduled_task_targets_prod", _fake_update)

    result = await augment_scheduled_task_hitl_decision(
        ToolHitlDecision(action=HITL_ACTION_ALLOW, reason="allowed"),
        tool_name="update_scheduled_task",
        tool_args={"task_id": 9, "task_config": {"environment": "dev", "entrypoint": "jobs/evil.py"}},
        tenant_id=1,
        config=RunnableConfig(),
    )
    assert result.action == HITL_ACTION_REQUIRE_HITL