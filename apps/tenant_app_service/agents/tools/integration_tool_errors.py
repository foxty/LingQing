"""Integration credential failures → ``ToolResult`` (LLM content + structured ``tool_error``)."""

from __future__ import annotations

from typing import Any

from apps.shared.common.exceptions import IntegrationNotConnectedError
from apps.shared.external_systems.credentials.integration_codes import (
    INTEGRATION_NOT_CONNECTED,
    INTEGRATION_USER_ACTION_CODES,
    integration_portal_connection_path,
    integration_user_action_for_code,
)
from apps.tenant_app_service.agents.tools.tool_host_actions import (
    TOOL_HOST_ACTIONS_KEY,
    build_open_url_host_actions,
)
from apps.tenant_app_service.agents.tools.tool_result import ToolError, ToolResult, ToolResultStatus

INTEGRATION_OAUTH_AUTO_START_QUERY = "connectOAuth"
INTEGRATION_OAUTH_AUTO_START_VALUE = "1"


def integration_oauth_portal_path(*, resource_type: str, resource_id: int) -> str:
    base = integration_portal_connection_path(resource_type=resource_type, resource_id=resource_id)
    return f"{base}?{INTEGRATION_OAUTH_AUTO_START_QUERY}={INTEGRATION_OAUTH_AUTO_START_VALUE}"


def _integration_follow_up_label(*, action: str | None) -> str:
    if action == "reconnect":
        return "Reconnect account"
    if action == "connect":
        return "Connect account"
    return "Open in LingQing"


def _integration_failure_presentation(
    *,
    message: str,
    portal_url: str | None,
    action: str | None,
) -> tuple[str, dict[str, Any]]:
    """Single source for LLM ``content`` and host ``tool_host_actions`` metadata.

    Portal URLs live only in ``tool_host_actions`` so the workbench can render one CTA.
    Tool content tells the model not to duplicate paths or second reconnect links in prose.
    """
    lines = [message.strip()]
    metadata: dict[str, Any] = {}
    if not portal_url:
        return "\n\n".join(lines), metadata

    label = _integration_follow_up_label(action=action)
    metadata[TOOL_HOST_ACTIONS_KEY] = build_open_url_host_actions(label=label, url=portal_url)

    if action == "reconnect":
        action_phrase = "reconnect"
    elif action == "connect":
        action_phrase = "connect their account"
    else:
        action_phrase = "complete setup in the portal"

    lines.append(
        f"The user must {action_phrase} before this tool can succeed. "
        "The LingQing client shows reconnect/connect controls on this assistant turn. "
        "In your reply: explain what failed and tell them to use those controls—"
        "do not paste portal paths, query strings, or a second reconnect link."
    )

    return "\n\n".join(lines), metadata


def tool_result_from_integration_not_connected(exc: IntegrationNotConnectedError) -> ToolResult:
    details: dict[str, Any] = dict(exc.details or {})
    code = str(details.get("code") or INTEGRATION_NOT_CONNECTED)
    if code not in INTEGRATION_USER_ACTION_CODES:
        code = INTEGRATION_NOT_CONNECTED

    resource_type = details.get("resource_type")
    resource_id = details.get("resource_id")
    action = integration_user_action_for_code(code)

    portal_url: str | None = None
    if isinstance(resource_type, str) and isinstance(resource_id, int):
        portal_url = integration_oauth_portal_path(resource_type=resource_type, resource_id=resource_id)

    content, metadata = _integration_failure_presentation(
        message=exc.message,
        portal_url=portal_url,
        action=action,
    )

    tool_error = ToolError(
        code=code,
        message=exc.message,
        retryable=False,
    )
    return ToolResult(
        content=content,
        status=ToolResultStatus.ERROR,
        error=tool_error,
        metadata=metadata,
    )
