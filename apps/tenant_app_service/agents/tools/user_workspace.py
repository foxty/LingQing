"""Agent tools for the per-user persistent bash workspace (host files, not sandbox-only)."""

from __future__ import annotations

from langchain_core.runnables import RunnableConfig
from langchain_core.tools import tool

from apps.shared.common.exceptions import ValidationError
from apps.shared.infra.logging import get_logger
from apps.shared.user_workspace.service import UserWorkspaceService
from apps.tenant_app_service.agents.context import extract_runtime_context
from apps.tenant_app_service.agents.tools.tool_result import ToolResult

logger = get_logger(__name__)


@tool
async def list_user_workspace_files(
    config: RunnableConfig,
    path_prefix: str = "",
    name_glob: str | None = None,
    max_files: int = 200,
) -> ToolResult:
    """List workspace files with optional subdir scope and basename glob (capped).

    Use ``path_prefix`` to scope to a subdirectory (e.g. ``scripts``, ``threads/abc``).
    Use ``name_glob`` for shell-style basename filters (e.g. ``*.js``, ``a*.md``).
    Prefer this over ``run_bash_script`` for discovery: bounded output and path policy.
    For content search use ``grep_user_workspace``; for a known path use ``read_*``.

    Args:
        path_prefix: List only under this relative directory (empty = whole workspace).
        name_glob: Optional glob on file basename only (not full path).
        max_files: Max paths returned (server cap 500); ``truncated`` when more match.
    """
    try:
        runtime = extract_runtime_context(config)
        service = UserWorkspaceService.for_actor(
            tenant_id=runtime.user.tenant_id,
            user_id=runtime.user.user_id,
        )
        return ToolResult.success(
            service.list_files(
                path_prefix=path_prefix,
                name_glob=name_glob,
                max_files=max_files,
            )
        )
    except Exception as e:
        logger.exception("Failed to list user workspace files")
        return ToolResult.error_result(str(e), code="USER_WORKSPACE_LIST_FAILED")


@tool
async def grep_user_workspace(
    pattern: str,
    config: RunnableConfig,
    case_insensitive: bool = False,
    max_matches: int = 100,
) -> ToolResult:
    r"""Search the user's workspace files with a Python regex (same rules as live-app grep).

    Match entries include a ``path`` field — use that value verbatim for read/write/patch.

    Args:
        pattern: Regex (Python ``re`` syntax), e.g. ``\berror\b``.
        case_insensitive: If true, use case-insensitive matching.
        max_matches: Stop after this many matches (server may cap below 500).
    """
    try:
        runtime = extract_runtime_context(config)
        service = UserWorkspaceService.for_actor(
            tenant_id=runtime.user.tenant_id,
            user_id=runtime.user.user_id,
        )
        result = service.grep_files(
            pattern,
            case_insensitive=case_insensitive,
            max_matches=max_matches,
        )
        return ToolResult.success(result)
    except ValidationError as e:
        code = e.details.get("code", "USER_WORKSPACE_GREP_VALIDATION_ERROR")
        return ToolResult.error_result(e.message, code=code)
    except Exception as e:
        logger.exception("Failed to grep user workspace")
        return ToolResult.error_result(str(e), code="USER_WORKSPACE_GREP_FAILED")


@tool
async def read_user_workspace_file(path: str, config: RunnableConfig) -> ToolResult:
    """Read one file from the user's workspace by relative path.

    Path is relative to the workspace root (same tree as bash sandbox ``/workspace``).
    Leading ``/`` is stripped server-side; prefer paths from list or grep (e.g. ``notes.md``).

    Args:
        path: Relative file path (for example ``notes.md`` or ``src/main.js``).
    """
    try:
        runtime = extract_runtime_context(config)
        service = UserWorkspaceService.for_actor(
            tenant_id=runtime.user.tenant_id,
            user_id=runtime.user.user_id,
        )
        content = service.read_file(path)
        return ToolResult.success({"path": path, "file_ref": path, "content": content})
    except ValidationError as e:
        code = e.details.get("code", "USER_WORKSPACE_READ_VALIDATION_ERROR")
        return ToolResult.error_result(e.message, code=code)
    except Exception as e:
        logger.exception("Failed to read user workspace file")
        return ToolResult.error_result(str(e), code="USER_WORKSPACE_READ_FAILED")


@tool
async def write_user_workspace_file(path: str, content: str, config: RunnableConfig) -> ToolResult:
    """Write a file in the user's workspace (full content replace, atomic write).

    Path is relative to the workspace root; leading ``/`` is stripped server-side.

    Args:
        path: Relative file path (for example ``notes.md``).
        content: Full file content to write (empty string is allowed).
    """
    try:
        runtime = extract_runtime_context(config)
        service = UserWorkspaceService.for_actor(
            tenant_id=runtime.user.tenant_id,
            user_id=runtime.user.user_id,
        )
        result = service.write_file(path, content)
        return ToolResult.success({**result, "file_ref": result.get("path", path)})
    except ValidationError as e:
        code = e.details.get("code", "USER_WORKSPACE_WRITE_VALIDATION_ERROR")
        return ToolResult.error_result(e.message, code=code)
    except Exception as e:
        logger.exception("Failed to write user workspace file")
        return ToolResult.error_result(str(e), code="USER_WORKSPACE_WRITE_FAILED")


@tool
async def patch_user_workspace_file(
    path: str,
    old_text: str,
    new_text: str,
    config: RunnableConfig,
) -> ToolResult:
    """Replace exactly one occurrence of ``old_text`` with ``new_text`` in a workspace file.

    More token-efficient than write for small edits. ``old_text`` must match byte-for-byte
    and occur exactly once. Path is relative to the workspace root; leading ``/`` is stripped.

    Args:
        path: Relative file path (for example ``src/main.js``).
        old_text: Exact substring to find once.
        new_text: Replacement text (empty string deletes the match).
    """
    try:
        runtime = extract_runtime_context(config)
        service = UserWorkspaceService.for_actor(
            tenant_id=runtime.user.tenant_id,
            user_id=runtime.user.user_id,
        )
        result = service.patch_file(path, old_text, new_text)
        return ToolResult.success(result)
    except ValidationError as e:
        code = e.details.get("code", "USER_WORKSPACE_PATCH_VALIDATION_ERROR")
        return ToolResult.error_result(e.message, code=code)
    except Exception as e:
        logger.exception("Failed to patch user workspace file")
        return ToolResult.error_result(str(e), code="USER_WORKSPACE_PATCH_FAILED")
