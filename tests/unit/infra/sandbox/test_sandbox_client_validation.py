"""Unit tests for SandboxClient input validation."""

from __future__ import annotations

import pytest

from apps.shared.infra.sandbox.client import SandboxClient, SandboxExecutionContext, SandboxValidationError


def _minimal_context() -> SandboxExecutionContext:
    return SandboxExecutionContext(
        tenant_id=1,
        user_id=1,
        thread_id="thread-1",
        session_id="session-1",
        agent_id=1,
        tool_name="run_bash_script",
    )


@pytest.mark.asyncio
async def test_sandbox_client_rejects_non_allowlisted_working_dir():
    client = SandboxClient()
    with pytest.raises(SandboxValidationError) as exc_info:
        await client.execute(
            command="echo hi",
            timeout_seconds=30,
            context=_minimal_context(),
            working_dir="/skills-tenant/html-ppt",
        )
    err = exc_info.value
    assert err.code == "SANDBOX_INVALID_WORKDIR"
    assert "cd <directory>" in err.message


@pytest.mark.asyncio
async def test_sandbox_client_rejects_app_root_without_mount_subpath():
    client = SandboxClient()
    with pytest.raises(SandboxValidationError) as exc_info:
        await client.execute(
            command="echo hi",
            timeout_seconds=30,
            context=_minimal_context(),
            working_dir="/app_root",
            app_root_subpath=None,
        )
    assert exc_info.value.code == "SANDBOX_INVALID_WORKDIR"
    assert "app_context" in exc_info.value.message