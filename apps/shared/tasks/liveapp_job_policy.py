"""Policy helpers for liveapp_job scheduled task environment (DAI-31)."""

from __future__ import annotations

import os

from apps.shared.common.live_app_environment import (
    DEFAULT_LIVE_APP_ENVIRONMENT,
    normalize_live_app_environment,
)

LIVEAPP_JOB_ENVIRONMENT_REQUIRED_MESSAGE = "environment 必填"

_LEGACY_ENV_DEFAULT_ENV = "LIVEAPP_JOB_LEGACY_ENVIRONMENT_DEFAULT"


def liveapp_job_legacy_environment_default_enabled() -> bool:
    """Read-only rollback switch: omitted environment defaults to prod on create/update."""
    return os.environ.get(_LEGACY_ENV_DEFAULT_ENV, "").strip().lower() in {"1", "true", "yes"}


def _environment_key_missing(task_config: dict) -> bool:
    if "environment" not in task_config:
        return True
    value = task_config.get("environment")
    return value is None or (isinstance(value, str) and not value.strip())


def require_liveapp_job_environment_for_write(task_config: dict) -> None:
    """Validate create/update payloads unless legacy default rollback is enabled."""
    if liveapp_job_legacy_environment_default_enabled():
        return
    if _environment_key_missing(task_config):
        raise ValueError(LIVEAPP_JOB_ENVIRONMENT_REQUIRED_MESSAGE)


def resolve_liveapp_job_environment_for_execution(task_config: dict) -> str:
    """Runtime resolution: grandfather tasks without stored environment still run as prod."""
    if not _environment_key_missing(task_config):
        return normalize_live_app_environment(str(task_config["environment"]))
    return DEFAULT_LIVE_APP_ENVIRONMENT


def liveapp_job_environment_unset(task_config: dict) -> bool:
    """True when persisted task_config has no explicit environment."""
    return _environment_key_missing(task_config)


def liveapp_job_task_config_targets_prod(task_config: dict) -> bool:
    """True when effective environment is prod (including grandfather omission at runtime)."""
    return resolve_liveapp_job_environment_for_execution(task_config) == "prod"
