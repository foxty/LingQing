"""Tests for sandbox scheduled task config validation."""

import pytest
from pydantic import ValidationError as PydanticValidationError

from apps.shared.tasks.sandbox_task_validation import (
    normalize_liveapp_job_task_config,
    normalize_skill_call_task_config,
    validate_liveapp_job_entrypoint,
    validate_skill_call_entrypoint,
)
from apps.tenant_app_service.agents.tools.scheduler import ScheduleTaskSchema, UpdateScheduledTaskSchema


class TestLiveappJobEntrypointValidation:
    @pytest.mark.parametrize(
        "entrypoint",
        [
            "jobs/x.py; id",
            "jobs/$(id).py",
            "/etc/passwd",
            "../../x.py",
            "jobs/x.py\nid",
        ],
    )
    def test_rejects_injection_and_escape_attempts(self, entrypoint: str):
        with pytest.raises(ValueError):
            validate_liveapp_job_entrypoint(entrypoint)

    def test_accepts_relative_path(self):
        assert validate_liveapp_job_entrypoint("jobs/sync_weather.py") == "jobs/sync_weather.py"


class TestSkillCallEntrypointValidation:
    def test_rejects_shell_injection(self):
        with pytest.raises(ValueError):
            validate_skill_call_entrypoint("pkg.mod; id:run")

    def test_accepts_module_and_callable(self):
        assert validate_skill_call_entrypoint("pkg.mod:run") == "pkg.mod:run"


class TestEnvironmentValidation:
    @pytest.mark.parametrize("environment", [".", "../..", "", "staging"])
    def test_schedule_schema_rejects_invalid_environment(self, environment: str):
        with pytest.raises(PydanticValidationError):
            ScheduleTaskSchema.model_validate(
                {
                    "task_description": "job",
                    "schedule_type": "once",
                    "schedule_spec": "+1h",
                    "task_type": "liveapp_job",
                    "task_config": {
                        "app_id": 1,
                        "job_name": "test",
                        "entrypoint": "jobs/x.py",
                        "environment": environment,
                    },
                }
            )

    @pytest.mark.parametrize("environment", ["dev", "test", "prod", "PROD"])
    def test_schedule_schema_accepts_valid_environments(self, environment: str):
        schema = ScheduleTaskSchema.model_validate(
            {
                "task_description": "job",
                "schedule_type": "once",
                "schedule_spec": "+1h",
                "task_type": "liveapp_job",
                "task_config": {
                    "app_id": 1,
                    "job_name": "test",
                    "entrypoint": "jobs/x.py",
                    "environment": environment,
                },
            }
        )
        normalized = normalize_liveapp_job_task_config(schema.task_config)
        assert normalized["environment"] in {"dev", "test", "prod"}


class TestScheduleTaskSchemaLiveappJob:
    @pytest.mark.parametrize(
        "entrypoint",
        ["jobs/x.py; id", "jobs/$(id).py", "/etc/passwd", "../../x.py"],
    )
    def test_schema_rejects_bad_entrypoints(self, entrypoint: str):
        with pytest.raises(PydanticValidationError):
            ScheduleTaskSchema.model_validate(
                {
                    "task_description": "job",
                    "schedule_type": "once",
                    "schedule_spec": "+1h",
                    "task_type": "liveapp_job",
                    "task_config": {
                        "app_id": 1,
                        "job_name": "test",
                        "entrypoint": entrypoint,
                        "environment": "dev",
                    },
                }
            )

    def test_schema_rejects_missing_environment(self):
        with pytest.raises(PydanticValidationError) as exc_info:
            ScheduleTaskSchema.model_validate(
                {
                    "task_description": "job",
                    "schedule_type": "once",
                    "schedule_spec": "+1h",
                    "task_type": "liveapp_job",
                    "task_config": {
                        "app_id": 1,
                        "job_name": "test",
                        "entrypoint": "jobs/x.py",
                    },
                }
            )
        assert "environment" in str(exc_info.value).lower()


class TestUpdateScheduledTaskSchema:
    def test_rejects_entrypoint_injection_when_task_type_set(self):
        with pytest.raises(PydanticValidationError):
            UpdateScheduledTaskSchema.model_validate(
                {
                    "task_id": 1,
                    "task_type": "liveapp_job",
                    "task_config": {
                        "app_id": 1,
                        "job_name": "test",
                        "entrypoint": "jobs/x.py; id",
                    },
                }
            )

    def test_skill_call_rejects_injected_entrypoint(self):
        with pytest.raises(PydanticValidationError):
            ScheduleTaskSchema.model_validate(
                {
                    "task_description": "skill",
                    "schedule_type": "once",
                    "schedule_spec": "+1h",
                    "task_type": "skill_call",
                    "task_config": {"skill_id": "weather", "entrypoint": "pkg.mod; id:run"},
                }
            )

    def test_skill_call_accepts_valid_entrypoint(self):
        schema = ScheduleTaskSchema.model_validate(
            {
                "task_description": "skill",
                "schedule_type": "once",
                "schedule_spec": "+1h",
                "task_type": "skill_call",
                "task_config": {"skill_id": "weather", "entrypoint": "pkg.mod:run"},
            }
        )
        assert normalize_skill_call_task_config(schema.task_config)["entrypoint"] == "pkg.mod:run"