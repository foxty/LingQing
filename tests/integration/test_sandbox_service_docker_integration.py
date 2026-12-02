"""Sandbox controller integration tests that run real ``docker run`` (not mocked subprocess).

Skill package installation is stubbed so the suite does not launch nested installer
containers; the execute/bash path still exercises ephemeral runner containers.
Requires a local Docker daemon (same as other integration tests using testcontainers).
"""

from __future__ import annotations

import importlib
import shutil
from pathlib import Path
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from apps.shared.common.data_paths import get_tenant_bash_workspace_dir
from tests.integration.conftest import _ensure_docker_daemon_available
from tests.integration.helpers.sandbox_integration import (
    build_sandbox_execute_payload,
    provision_sandbox_data_root,
    sandbox_controller_env,
)

pytestmark = pytest.mark.integration

_REPO_ROOT = Path(__file__).resolve().parents[2]
_SANDBOX_INTEG_DATA_PARENT = _REPO_ROOT / ".integration_sandbox_data"


@pytest.fixture
def real_docker_sandbox_module(monkeypatch: pytest.MonkeyPatch):
    """Reload sandbox server with real Docker execution and a temp DATA_ROOT.

    Data lives under the repo tree so bind mounts work with VM Docker (Colima),
    which typically shares ``/Users/...`` but not ``/private/var/...`` pytest temps.
    """
    _ensure_docker_daemon_available()

    _SANDBOX_INTEG_DATA_PARENT.mkdir(parents=True, exist_ok=True)
    data_root = _SANDBOX_INTEG_DATA_PARENT / uuid4().hex
    data_root.mkdir(parents=True, exist_ok=True)
    provision_sandbox_data_root(data_root)

    for key, value in sandbox_controller_env(data_root).items():
        monkeypatch.setenv(key, value)

    import apps.sandbox_service.server as server_module

    server_module = importlib.reload(server_module)

    async def _noop_ensure_skill_packages(skills_root: str, packages_root: str) -> None:
        return None

    monkeypatch.setattr(
        server_module._skill_package_installer,
        "ensure_skill_packages",
        _noop_ensure_skill_packages,
    )

    try:
        yield server_module
    finally:
        shutil.rmtree(data_root, ignore_errors=True)


def test_execute_bash_real_container_echo_stdout(real_docker_sandbox_module) -> None:
    client = TestClient(real_docker_sandbox_module.app)
    response = client.post(
        "/execute/bash",
        json=build_sandbox_execute_payload(command="echo sandbox-integration-ok"),
    )
    assert response.status_code == 200
    body = response.json()
    assert body["ok"] is True
    result = body["result"]
    assert result["exit_code"] == 0
    assert "sandbox-integration-ok" in result["stdout"]
    assert result["timed_out"] is False


def test_execute_bash_real_container_reads_workspace_bind(real_docker_sandbox_module) -> None:
    client = TestClient(real_docker_sandbox_module.app)
    response = client.post(
        "/execute/bash",
        json=build_sandbox_execute_payload(command="cat /workspace/host_seed.txt"),
    )
    assert response.status_code == 200
    assert response.json()["result"]["exit_code"] == 0
    assert "from-host" in response.json()["result"]["stdout"]


def test_execute_bash_real_container_cd_subdir_in_command(real_docker_sandbox_module) -> None:
    data_root = Path(real_docker_sandbox_module.WORKSPACE_DATA_ROOT)
    workspace = Path(
        get_tenant_bash_workspace_dir(str(data_root), tenant_id=1, user_id=2),
    )
    subdir = workspace / "threads" / "deck-a"
    subdir.mkdir(parents=True, exist_ok=True)

    client = TestClient(real_docker_sandbox_module.app)
    response = client.post(
        "/execute/bash",
        json=build_sandbox_execute_payload(
            command="cd /workspace/threads/deck-a && pwd",
        ),
    )
    assert response.status_code == 200
    result = response.json()["result"]
    assert result["exit_code"] == 0
    assert "/workspace/threads/deck-a" in result["stdout"]


def test_execute_bash_real_container_tenant_skills_mount_readonly(
    real_docker_sandbox_module,
) -> None:
    client = TestClient(real_docker_sandbox_module.app)
    response = client.post(
        "/execute/bash",
        json=build_sandbox_execute_payload(
            command="test -f /skills-tenant/demo-skill/SKILL.md && echo tenant-skill-mounted",
        ),
    )
    assert response.status_code == 200
    result = response.json()["result"]
    assert result["exit_code"] == 0
    assert "tenant-skill-mounted" in result["stdout"]


def test_execute_bash_real_container_app_root_mount(real_docker_sandbox_module) -> None:
    data_root = Path(real_docker_sandbox_module.WORKSPACE_DATA_ROOT)
    app_root = data_root / "tenants" / "tenant_1" / "apps" / "app_2" / "env" / "dev"
    app_root.mkdir(parents=True, exist_ok=True)
    (app_root / "marker.txt").write_text("app-root-data\n", encoding="utf-8")

    client = TestClient(real_docker_sandbox_module.app)
    response = client.post(
        "/execute/bash",
        json=build_sandbox_execute_payload(
            command="cat /app_root/marker.txt",
            working_dir="/app_root",
            app_root_subpath="tenants/tenant_1/apps/app_2/env/dev",
        ),
    )
    assert response.status_code == 200
    result = response.json()["result"]
    assert result["exit_code"] == 0
    assert "app-root-data" in result["stdout"]


def test_execute_bash_http_rejects_invalid_working_dir_real_stack(real_docker_sandbox_module) -> None:
    client = TestClient(real_docker_sandbox_module.app)
    response = client.post(
        "/execute/bash",
        json=build_sandbox_execute_payload(
            command="echo hi",
            working_dir="/skills-tenant/html-ppt",
        ),
    )
    assert response.status_code == 400
    assert "working_dir must be" in response.json()["detail"]


@pytest.mark.asyncio
async def test_sandbox_client_execute_real_docker_via_asgi(
    monkeypatch: pytest.MonkeyPatch,
    real_docker_sandbox_module,
) -> None:
    """SandboxClient → ASGI controller → real ephemeral runner container."""
    from httpx import ASGITransport, AsyncClient

    from apps.config import EnvConfig
    from apps.shared.infra.sandbox.client import SandboxClient, SandboxExecutionContext

    transport = ASGITransport(app=real_docker_sandbox_module.app)

    class _AsgiSandboxClient(SandboxClient):
        async def _execute_request(self, request_payload, controller_url, controller_timeout, **kwargs):
            async with AsyncClient(transport=transport, base_url="http://testserver") as http_client:
                response = await http_client.post("/execute/bash", json=request_payload)
                return response.status_code, response.json()

    monkeypatch.setattr(EnvConfig, "AGENT_SANDBOX_BASE_URL", "http://testserver")

    client = _AsgiSandboxClient()
    try:
        result = await client.execute(
            command="echo client-stack-ok",
            timeout_seconds=30,
            context=SandboxExecutionContext(
                tenant_id=1,
                user_id=2,
                thread_id="t-client",
                session_id="s-client",
                agent_id=3,
                tool_name="run_bash_script",
            ),
            working_dir="/workspace",
            app_root_subpath=None,
        )
    finally:
        await client.close()

    assert result.ok is True
    assert result.exit_code == 0
    assert "client-stack-ok" in result.stdout