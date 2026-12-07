"""Integration not-connected → structured tool errors."""

from apps.shared.common.domain.types import RESOURCE_TYPE_DATA_SOURCE
from apps.shared.common.exceptions import IntegrationNotConnectedError
from apps.shared.external_systems.credentials.integration_codes import INTEGRATION_RECONNECT_REQUIRED
from apps.tenant_app_service.agents.tools.integration_tool_errors import tool_result_from_integration_not_connected
from apps.tenant_app_service.agents.tools.tool_result import ToolResultStatus


def test_tool_result_from_integration_reconnect_required():
    exc = IntegrationNotConnectedError(
        "Integration credentials expired; reconnect to continue",
        {
            "code": INTEGRATION_RECONNECT_REQUIRED,
            "resource_type": RESOURCE_TYPE_DATA_SOURCE,
            "resource_id": 7,
        },
    )
    result = tool_result_from_integration_not_connected(exc)

    assert result.status == ToolResultStatus.ERROR
    assert result.error is not None
    assert result.error.code == INTEGRATION_RECONNECT_REQUIRED
    assert result.error.details is not None
    assert result.error.details["connection_path"] == "/data-sources/7/assets"
    assert result.error.details["action"] == "reconnect"
    assert result.error.hint