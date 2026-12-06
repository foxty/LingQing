"""Validation helpers for sandbox scheduled tasks (liveapp_job, skill_call)."""

from __future__ import annotations

import posixpath
import re
from pathlib import PurePosixPath

from apps.shared.common.live_app_environment import normalize_live_app_environment
from apps.shared.tasks.liveapp_job_policy import (
    liveapp_job_legacy_environment_default_enabled,
    require_liveapp_job_environment_for_write,
    resolve_liveapp_job_environment_for_execution,
)

_SHELL_METACHAR_PATTERN = re.compile(r"[;|&$()<>`\n\r]")

_PYTHON_IDENTIFIER = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


def _reject_shell_metacharacters(value: str, *, field: str) -> None:
    if _SHELL_METACHAR_PATTERN.search(value):
        raise ValueError(f"{field} contains disallowed shell metacharacters")


def validate_liveapp_job_entrypoint(entrypoint: str) -> str:
    """Validate a liveapp job script path for safe inclusion in a bash command."""
    if not isinstance(entrypoint, str) or not entrypoint.strip():
        raise ValueError("entrypoint is required for liveapp_job")
    stripped = entrypoint.strip()
    _reject_shell_metacharacters(stripped, field="entrypoint")
    if stripped.startswith("/"):
        raise ValueError("entrypoint must be a relative path under /app_root")
    path = PurePosixPath(stripped)
    if path.is_absolute():
        raise ValueError("entrypoint must be a relative path under /app_root")
    if any(part == ".." for part in path.parts):
        raise ValueError("entrypoint must not contain '..' path segments")
    resolved = posixpath.normpath(posixpath.join("/app_root", stripped))
    if not resolved.startswith("/app_root/") and resolved != "/app_root":
        raise ValueError("entrypoint must resolve within /app_root")
    return stripped


def validate_skill_call_entrypoint(entrypoint: str) -> str:
    """Validate skill_call entrypoint as pkg.mod or pkg.mod:func."""
    if not entrypoint:
        return entrypoint
    stripped = entrypoint.strip()
    _reject_shell_metacharacters(stripped, field="entrypoint")
    module_part, sep, attr_part = stripped.partition(":")
    if sep and not attr_part:
        raise ValueError("skill_call entrypoint must be pkg.mod or pkg.mod:func")
    if not module_part:
        raise ValueError("skill_call entrypoint module path is required")
    for segment in module_part.split("."):
        if not segment or not _PYTHON_IDENTIFIER.match(segment):
            raise ValueError("skill_call entrypoint module path must use valid Python identifiers")
    if attr_part and not _PYTHON_IDENTIFIER.match(attr_part):
        raise ValueError("skill_call entrypoint function name must be a valid Python identifier")
    return stripped


def normalize_liveapp_job_task_config(task_config: dict, *, for_persist: bool = False) -> dict:
    """Normalize and validate liveapp_job task_config fields."""
    missing = [k for k in ("app_id", "job_name", "entrypoint") if k not in task_config]
    if missing:
        raise ValueError(f"task_config missing required keys for liveapp_job: {missing}")
    app_id = task_config["app_id"]
    if not isinstance(app_id, int) or app_id <= 0:
        raise ValueError("task_config.app_id must be a positive integer")
    job_name = task_config["job_name"]
    if not isinstance(job_name, str) or not job_name.strip():
        raise ValueError("task_config.job_name is required for liveapp_job")
    entrypoint = validate_liveapp_job_entrypoint(str(task_config["entrypoint"]))
    if for_persist:
        require_liveapp_job_environment_for_write(task_config)
        raw_env = task_config.get("environment")
        if raw_env in (None, "") and liveapp_job_legacy_environment_default_enabled():
            raw_env = "prod"
        environment = normalize_live_app_environment(str(raw_env))
    else:
        environment = resolve_liveapp_job_environment_for_execution(task_config)
    normalized = dict(task_config)
    normalized["app_id"] = app_id
    normalized["job_name"] = job_name.strip()
    normalized["entrypoint"] = entrypoint
    normalized["environment"] = environment
    return normalized


def normalize_skill_call_task_config(task_config: dict) -> dict:
    """Normalize and validate skill_call task_config fields."""
    if not task_config.get("skill_id"):
        raise ValueError("task_config must include 'skill_id' for skill_call tasks")
    normalized = dict(task_config)
    entrypoint = task_config.get("entrypoint", "")
    if entrypoint is not None and entrypoint != "":
        normalized["entrypoint"] = validate_skill_call_entrypoint(str(entrypoint))
    return normalized


def validate_liveapp_job_task_config_values(task_config: dict) -> None:
    """Validate liveapp_job task_config without mutating (schema-level checks)."""
    normalize_liveapp_job_task_config(task_config, for_persist=True)


def validate_skill_call_task_config_values(task_config: dict) -> None:
    """Validate skill_call task_config without mutating (schema-level checks)."""
    normalize_skill_call_task_config(task_config)


async def preflight_liveapp_job_task_config(
    db_session,
    *,
    tenant_id: int,
    actor,
    task_config: dict,
) -> dict:
    """Validate liveapp_job config and verify actor can access the target app."""
    from apps.shared.common.domain.actor import ActorContext
    from apps.shared.common.exceptions import ResourceNotFoundError, ValidationError
    from apps.shared.live_app.service import LiveAppService

    normalized = normalize_liveapp_job_task_config(task_config, for_persist=True)
    if not isinstance(actor, ActorContext):
        raise TypeError("actor must be ActorContext")
    service = LiveAppService.create(tenant_id=tenant_id, db_session=db_session)
    try:
        await service.get_app_for_actor(app_id=normalized["app_id"], actor=actor)
    except ResourceNotFoundError as exc:
        raise ValidationError(str(exc), details=getattr(exc, "details", None) or {}) from exc
    except ValidationError:
        raise
    return normalized
