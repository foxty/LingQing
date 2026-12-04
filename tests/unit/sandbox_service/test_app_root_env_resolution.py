from __future__ import annotations

import importlib
from pathlib import Path

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient


@pytest.fixture
def sandbox_server_module(monkeypatch: pytest.MonkeyPatch, tmp_path: Path):
    data_root = tmp_path / "data-root"
    data_root.mkdir(parents=True, exist_ok=True)
    # Layout used by semantic env checks and path resolution.
    live_app_env_dev = (
        data_root / "tenants" / "tenant_1" / "apps" / "app_2" / "env" / "dev"
    )
    live_app_env_dev.mkdir(parents=True, exist_ok=True)

    env = {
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
        "DATA_ROOT_PATH": str(data_root),
        "DATA_ROOT_HOST_PATH": str(data_root),
        "SANDBOX_RUNNER_SSL_NO_VERIFY": "",
        "EGRESS_PROXY_URL": "",
    }
    for key, value in env.items():
        monkeypatch.setenv(key, value)

    import apps.sandbox_service.server as server_module

    return importlib.reload(server_module)


def _payload(*, app_root_subpath: str) -> dict:
    return {
        "command": "echo hello",
        "timeout_seconds": 5,
        "working_dir": "/app_root",
        "request_context": {
            "tenant_id": 1,
            "user_id": 2,
            "thread_id": "t-1",
            "session_id": "s-1",
            "agent_id": 3,
            "tool_name": "run_bash_script",
            "command_hash": "abc123",
            "app_root_subpath": app_root_subpath,
        },
    }


@pytest.mark.parametrize(
    "subpath",
    [
        "tenants/tenant_1/apps/app_2/env/.",
        "tenants/tenant_1/apps/app_2/env/./",
        "tenants/tenant_1/apps/app_2/env",
        "tenants/tenant_1/apps/app_2/env/prod/../test",
        "tenants/tenant_1/apps/app_2/env/staging",
        "tenants/tenant_1/apps/app_2/env/",
    ],
)
def test_resolve_optional_app_root_rejects_non_env_leaf(
    sandbox_server_module, subpath: str
) -> None:
    ctx = sandbox_server_module.SandboxExecuteRequestContext(
        tenant_id=1,
        user_id=2,
        thread_id="t-1",
        session_id="s-1",
        agent_id=3,
        tool_name="run_bash_script",
        command_hash="abc123",
        app_root_subpath=subpath,
    )
    with pytest.raises(HTTPException) as exc_info:
        sandbox_server_module._resolve_optional_app_root(ctx)
    assert exc_info.value.status_code == 400


def test_resolve_optional_app_root_accepts_dev_env_directory(sandbox_server_module) -> None:
    ctx = sandbox_server_module.SandboxExecuteRequestContext(
        tenant_id=1,
        user_id=2,
        thread_id="t-1",
        session_id="s-1",
        agent_id=3,
        tool_name="run_bash_script",
        command_hash="abc123",
        app_root_subpath="tenants/tenant_1/apps/app_2/env/dev",
    )
    resolved = sandbox_server_module._resolve_optional_app_root(ctx)
    assert resolved.endswith(f"{sandbox_server_module.os.sep}env{sandbox_server_module.os.sep}dev")


@pytest.mark.parametrize(
    "subpath",
    [
        "tenants/tenant_1/apps/app_2/env/.",
        "tenants/tenant_1/apps/app_2/env",
        "tenants/tenant_1/apps/app_2/env/staging",
    ],
)
def test_execute_bash_http_rejects_invalid_app_root_subpath_without_docker(
    monkeypatch: pytest.MonkeyPatch, sandbox_server_module, subpath: str
) -> None:
    docker_called: list[list[str]] = []

    async def _fake_create_subprocess_exec(*cmd, **kwargs):
        docker_called.append([str(part) for part in cmd])
        raise AssertionError("docker should not run for rejected app_root_subpath")

    monkeypatch.setattr(
        sandbox_server_module.asyncio,
        "create_subprocess_exec",
        _fake_create_subprocess_exec,
    )
    monkeypatch.setattr(
        sandbox_server_module._skill_package_installer,
        "ensure_skill_packages",
        lambda *_args, **_kwargs: None,
    )

    client = TestClient(sandbox_server_module.app)
    response = client.post("/execute/bash", json=_payload(app_root_subpath=subpath))

    assert response.status_code == 400
    assert docker_called == []


def test_execute_bash_http_mounts_only_dev_leaf(
    monkeypatch: pytest.MonkeyPatch, sandbox_server_module
) -> None:
    recorded_cmds: list[list[str]] = []

    async def _fake_ensure_skill_packages(skills_root: str, packages_root: str) -> None:
        return None

    class _FakeProcess:
        returncode = 0

        async def communicate(self):
            return b"ok\n", b""

    async def _fake_create_subprocess_exec(*cmd, **kwargs):
        recorded_cmds.append([str(part) for part in cmd])
        return _FakeProcess()

    monkeypatch.setattr(
        sandbox_server_module._skill_package_installer,
        "ensure_skill_packages",
        _fake_ensure_skill_packages,
    )
    monkeypatch.setattr(
        sandbox_server_module.asyncio,
        "create_subprocess_exec",
        _fake_create_subprocess_exec,
    )

    client = TestClient(sandbox_server_module.app)
    response = client.post(
        "/execute/bash",
        json=_payload(app_root_subpath="tenants/tenant_1/apps/app_2/env/dev"),
    )

    assert response.status_code == 200
    docker_cmd_text = " ".join(recorded_cmds[0])
    assert "dst=/app_root" in docker_cmd_text
    assert "/env/dev" in docker_cmd_text
    assert "/env," not in docker_cmd_text
    assert "/env/prod" not in docker_cmd_text