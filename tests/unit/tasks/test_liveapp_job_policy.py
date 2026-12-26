"""Unit tests for liveapp_job environment policy (DAI-31)."""

import pytest

from apps.shared.tasks.liveapp_job_policy import (
    LIVEAPP_JOB_ENVIRONMENT_REQUIRED_MESSAGE,
    liveapp_job_legacy_environment_default_enabled,
    liveapp_job_task_config_targets_prod,
    require_liveapp_job_environment_for_write,
    resolve_liveapp_job_environment_for_execution,
)
from apps.shared.tasks.sandbox_task_validation import normalize_liveapp_job_task_config


def test_require_environment_on_write():
    with pytest.raises(ValueError, match=LIVEAPP_JOB_ENVIRONMENT_REQUIRED_MESSAGE):
        require_liveapp_job_environment_for_write({"app_id": 1})


def test_grandfather_execution_resolves_prod():
    env = resolve_liveapp_job_environment_for_execution(
        {"app_id": 1, "job_name": "j", "entrypoint": "jobs/x.py"}
    )
    assert env == "prod"


def test_prod_detection_explicit():
    assert liveapp_job_task_config_targets_prod({"environment": "prod"}) is True
    assert liveapp_job_task_config_targets_prod({"environment": "dev"}) is False


def test_legacy_rollback_allows_missing_on_persist(monkeypatch):
    monkeypatch.setenv("LIVEAPP_JOB_LEGACY_ENVIRONMENT_DEFAULT", "1")
    assert liveapp_job_legacy_environment_default_enabled()
    normalized = normalize_liveapp_job_task_config(
        {"app_id": 1, "job_name": "j", "entrypoint": "jobs/x.py"},
        for_persist=True,
    )
    assert normalized["environment"] == "prod"


def test_runtime_normalize_without_persist_keeps_grandfather(monkeypatch):
    monkeypatch.delenv("LIVEAPP_JOB_LEGACY_ENVIRONMENT_DEFAULT", raising=False)
    normalized = normalize_liveapp_job_task_config(
        {"app_id": 1, "job_name": "j", "entrypoint": "jobs/x.py"},
        for_persist=False,
    )
    assert normalized["environment"] == "prod"


def test_legacy_rollback_keeps_backfilled_environment_field(monkeypatch):
    """Rollback switch affects only omitted env on write; persisted prod stays."""
    monkeypatch.setenv("LIVEAPP_JOB_LEGACY_ENVIRONMENT_DEFAULT", "1")
    backfilled = {
        "app_id": 1,
        "job_name": "j",
        "entrypoint": "jobs/x.py",
        "environment": "prod",
    }
    normalized = normalize_liveapp_job_task_config(backfilled, for_persist=True)
    assert normalized["environment"] == "prod"

    monkeypatch.delenv("LIVEAPP_JOB_LEGACY_ENVIRONMENT_DEFAULT", raising=False)
    with pytest.raises(ValueError, match=LIVEAPP_JOB_ENVIRONMENT_REQUIRED_MESSAGE):
        normalize_liveapp_job_task_config(
            {"app_id": 1, "job_name": "j", "entrypoint": "jobs/x.py"},
            for_persist=True,
        )