"""Map integration domain errors to agent tool results.

Call from each tool's ``except IntegrationNotConnectedError`` at the presentation boundary.
We intentionally avoid a shared ``@tool`` wrapper: tools differ in other handlers
(``AuthorizationError``, ``ValidationError``, RBAC, HITL, etc.).
"""

from __future__ import annotations

from typing import Any

from apps.shared.common.exceptions import IntegrationNotConnectedError
from apps.shared.external_systems.credentials.integration_codes import (
    INTEGRATION_NOT_CONNECTED,
    INTEGRATION_USER_ACTION_CODES,
    integration_portal_connection_path,
    integration_user_action_for_code,
)
from apps.tenant_app_service.agents.tools.tool_result import ToolError, ToolResult, ToolResultStatus


def tool_result_from_integration_not_connected(exc: IntegrationNotConnectedError) -> ToolResult:
    details: dict[str, Any] = dict(exc.details or {})
    code = str(details.get("code") or INTEGRATION_NOT_CONNECTED)
    if code not in INTEGRATION_USER_ACTION_CODES:
        code = INTEGRATION_NOT_CONNECTED

    resource_type = details.get("resource_type")
    resource_id = details.get("resource_id")
    action = integration_user_action_for_code(code)

    integration_error: dict[str, Any] = {
        "code": code,
        "resource_type": resource_type,
        "resource_id": resource_id,
        "action": action,
    }
    if isinstance(resource_type, str) and isinstance(resource_id, int):
        integration_error["connection_path"] = integration_portal_connection_path(
            resource_type=resource_type,
            resource_id=resource_id,
        )

    if action == "reconnect":
        hint = "User must reconnect this integration in the portal before retrying this tool."
    elif action == "connect":
        hint = "User must connect their account to this integration in the portal before retrying."
    else:
        hint = None

    tool_error = ToolError(
        code=code,
        message=exc.message,
        retryable=False,
        hint=hint,
        details=integration_error,
    )
    return ToolResult(
        content=exc.message,
        status=ToolResultStatus.ERROR,
        error=tool_error,
    )
