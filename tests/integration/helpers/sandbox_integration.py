"""Shared setup for sandbox controller integration tests (real ``docker run``)."""

from __future__ import annotations

from pathlib import Path


def provision_sandbox_data_root(
    data_root: Path,
    *,
    tenant_id: int = 1,
    user_id: int = 2,
) -> Path:
    """Create minimal DATA_ROOT layout expected by the sandbox controller."""
    root = data_root.resolve()
    (root / "skills").mkdir(parents=True, exist_ok=True)
    (root / "skill-packages").mkdir(parents=True, exist_ok=True)

    workspace = root / "tenants" / f"tenant_{tenant_id}" / "workspace" / f"user_{user_id}"
    workspace.mkdir(parents=True, exist_ok=True)
    (workspace / "host_seed.txt").write_text("from-host\n", encoding="utf-8")

    tenant_skills = root / "tenants" / f"tenant_{tenant_id}" / "skills" / "demo-skill"
    tenant_skills.mkdir(parents=True, exist_ok=True)
    (tenant_skills / "SKILL.md").write_text("name: demo\n", encoding="utf-8")

    (root / "tenants" / f"tenant_{tenant_id}" / "skill-packages").mkdir(parents=True, exist_ok=True)
    return workspace


def sandbox_controller_env(data_root: Path) -> dict[str, str]:
    """Environment for ``importlib.reload(apps.sandbox_service.server)`` in tests."""
    root = str(data_root.resolve())
    return {
        "SANDBOX_RUNNER_IMAGE": "python:3.11-slim",
        "SANDBOX_MAX_TIMEOUT_SECONDS": "60",
        "SANDBOX_OUTPUT_MAX_BYTES": "65536",
        "SANDBOX_MAX_COMMAND_CHARS": "4096",
        "SANDBOX_MAX_PARALLEL_WORKERS": "4",
        "SANDBOX_MAX_QUEUE_SIZE": "100",
        "SANDBOX_PER_TENANT_PARALLEL_LIMIT": "2",
        "SANDBOX_RUNNER_CPU_LIMIT": "0.5",
        "SANDBOX_RUNNER_MEMORY_LIMIT": "256m",
        "SANDBOX_RUNNER_PIDS_LIMIT": "64",
        "SANDBOX_RUNNER_NETWORK_MODE": "bridge",
        "DATA_ROOT_PATH": root,
        "DATA_ROOT_HOST_PATH": root,
        "SANDBOX_RUNNER_SSL_NO_VERIFY": "",
        "EGRESS_PROXY_URL": "",
        "SANDBOX_CONTROLLER_API_TOKEN": "",
    }


def build_sandbox_execute_payload(
    *,
    command: str = "echo hello",
    working_dir: str = "/workspace",
    app_root_subpath: str | None = None,
    tenant_id: int = 1,
    user_id: int = 2,
) -> dict:
    return {
        "command": command,
        "timeout_seconds": 30,
        "working_dir": working_dir,
        "request_context": {
            "tenant_id": tenant_id,
            "user_id": user_id,
            "thread_id": "t-integration",
            "session_id": "s-integration",
            "agent_id": 3,
            "tool_name": "run_bash_script",
            "command_hash": "integration-hash",
            "app_root_subpath": app_root_subpath,
        },
    }