"""Unit tests for per-user workspace agent tools (presentation layer)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from apps.shared.common.exceptions import ValidationError
from apps.tenant_app_service.agents.tools import user_workspace as user_workspace_tool
from apps.tenant_app_service.agents.tools.tool_result import ToolResultStatus


@pytest.fixture
def user_workspace_data_root(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> str:
    data_root = str(tmp_path / "data")
    monkeypatch.setattr("apps.config.EnvConfig.DATA_ROOT_PATH", data_root)
    return data_root


@pytest.mark.asyncio
async def test_read_user_workspace_file_accepts_leading_slash(
    runnable_config, user_workspace_data_root: str
) -> None:
    await user_workspace_tool.write_user_workspace_file.ainvoke(
        {"path": "slash.md", "content": "body\n"},
        config=runnable_config,
    )
    result = await user_workspace_tool.read_user_workspace_file.ainvoke(
        {"path": "/slash.md"},
        config=runnable_config,
    )
    assert result.status == ToolResultStatus.SUCCESS
    payload = json.loads(result.content)
    assert payload["content"] == "body\n"


@pytest.mark.asyncio
async def test_write_user_workspace_file_tool_success(
    runnable_config, user_workspace_data_root: str
) -> None:
    result = await user_workspace_tool.write_user_workspace_file.ainvoke(
        {"path": "notes.md", "content": "hello workspace\n"},
        config=runnable_config,
    )
    assert result.status == ToolResultStatus.SUCCESS
    payload = json.loads(result.content)
    assert payload["path"] == "notes.md"

    read_result = await user_workspace_tool.read_user_workspace_file.ainvoke(
        {"path": "notes.md"},
        config=runnable_config,
    )
    assert read_result.status == ToolResultStatus.SUCCESS
    read_payload = json.loads(read_result.content)
    assert read_payload["content"] == "hello workspace\n"


@pytest.mark.asyncio
async def test_patch_user_workspace_file_tool_success(
    runnable_config, user_workspace_data_root: str
) -> None:
    await user_workspace_tool.write_user_workspace_file.ainvoke(
        {"path": "src/main.js", "content": "const v = 'old';\n"},
        config=runnable_config,
    )
    result = await user_workspace_tool.patch_user_workspace_file.ainvoke(
        {
            "path": "src/main.js",
            "old_text": "'old'",
            "new_text": "'new'",
        },
        config=runnable_config,
    )
    assert result.status == ToolResultStatus.SUCCESS
    payload = json.loads(result.content)
    assert payload.get("patched") is True


@pytest.mark.asyncio
async def test_patch_user_workspace_file_text_not_found(monkeypatch, runnable_config) -> None:
    def _fake_patch(self, path: str, old_text: str, new_text: str):
        raise ValidationError(
            "old_text not found in file.",
            details={"code": "USER_WORKSPACE_PATCH_TEXT_NOT_FOUND", "path": path},
        )

    monkeypatch.setattr(user_workspace_tool.UserWorkspaceService, "patch_file", _fake_patch)

    result = await user_workspace_tool.patch_user_workspace_file.ainvoke(
        {
            "path": "missing.txt",
            "old_text": "nope",
            "new_text": "x",
        },
        config=runnable_config,
    )
    assert result.status == ToolResultStatus.ERROR
    assert result.error is not None
    assert result.error.code == "USER_WORKSPACE_PATCH_TEXT_NOT_FOUND"


@pytest.mark.asyncio
async def test_patch_user_workspace_file_ambiguous_match(monkeypatch, runnable_config) -> None:
    def _fake_patch(self, path: str, old_text: str, new_text: str):
        raise ValidationError(
            "old_text must occur exactly once.",
            details={"code": "USER_WORKSPACE_PATCH_NOT_UNIQUE", "path": path, "count": 2},
        )

    monkeypatch.setattr(user_workspace_tool.UserWorkspaceService, "patch_file", _fake_patch)

    result = await user_workspace_tool.patch_user_workspace_file.ainvoke(
        {"path": "dup.txt", "old_text": "a", "new_text": "b"},
        config=runnable_config,
    )
    assert result.status == ToolResultStatus.ERROR
    assert result.error is not None
    assert result.error.code == "USER_WORKSPACE_PATCH_NOT_UNIQUE"


@pytest.mark.asyncio
async def test_write_user_workspace_file_maps_validation_error(monkeypatch, runnable_config) -> None:
    def _fake_write(self, path: str, content: str):
        raise ValidationError("invalid", details={"code": "USER_WORKSPACE_WRITE_REJECTED"})

    monkeypatch.setattr(user_workspace_tool.UserWorkspaceService, "write_file", _fake_write)

    result = await user_workspace_tool.write_user_workspace_file.ainvoke(
        {"path": "bad.asp", "content": "x"},
        config=runnable_config,
    )
    assert result.status == ToolResultStatus.ERROR
    assert result.error is not None
    assert result.error.code == "USER_WORKSPACE_WRITE_REJECTED"


@pytest.mark.asyncio
async def test_write_user_workspace_file_unexpected_error(monkeypatch, runnable_config) -> None:
    def _fake_write(self, path: str, content: str):
        raise RuntimeError("disk full")

    monkeypatch.setattr(user_workspace_tool.UserWorkspaceService, "write_file", _fake_write)

    result = await user_workspace_tool.write_user_workspace_file.ainvoke(
        {"path": "x.txt", "content": "y"},
        config=runnable_config,
    )
    assert result.status == ToolResultStatus.ERROR
    assert result.error is not None
    assert result.error.code == "USER_WORKSPACE_WRITE_FAILED"