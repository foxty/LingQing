"""Integration not-connected → tool results for the LLM tool message."""

from apps.shared.common.domain.types import RESOURCE_TYPE_DATA_SOURCE
from apps.shared.common.exceptions import IntegrationNotConnectedError
from apps.shared.external_systems.credentials.integration_codes import (
    INTEGRATION_NOT_CONNECTED,
    INTEGRATION_RECONNECT_REQUIRED,
)
from apps.tenant_app_service.agents.tools.integration_tool_errors import (
    integration_oauth_portal_path,
    tool_result_from_integration_not_connected,
)
from apps.tenant_app_service.agents.tools.tool_host_actions import TOOL_HOST_ACTIONS_KEY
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
    assert result.error.hint is None
    assert result.error.details is None
    assert "/data-sources/7/assets?connectOAuth=1" not in result.content
    assert "do not paste portal paths" in result.content
    host_actions = result.metadata.get(TOOL_HOST_ACTIONS_KEY)
    assert isinstance(host_actions, dict)
    assert host_actions["actions"][0]["url"] == "/data-sources/7/assets?connectOAuth=1"
    assert host_actions["actions"][0]["label"] == "Reconnect account"


def test_tool_result_connect_required_host_actions():
    exc = IntegrationNotConnectedError(
        "Connect your account to continue",
        {
            "code": INTEGRATION_NOT_CONNECTED,
            "resource_type": RESOURCE_TYPE_DATA_SOURCE,
            "resource_id": 3,
        },
    )
    result = tool_result_from_integration_not_connected(exc)

    host_actions = result.metadata.get(TOOL_HOST_ACTIONS_KEY)
    assert host_actions["actions"][0]["label"] == "Connect account"
    assert "connect their account" in result.content


def test_tool_result_without_resource_context_has_no_host_actions():
    exc = IntegrationNotConnectedError(
        "Integration not connected",
        {"code": INTEGRATION_NOT_CONNECTED},
    )
    result = tool_result_from_integration_not_connected(exc)

    assert TOOL_HOST_ACTIONS_KEY not in result.metadata


def test_integration_oauth_portal_path():
    assert integration_oauth_portal_path(resource_type="data_source", resource_id=7) == (
        "/data-sources/7/assets?connectOAuth=1"
    )
    assert integration_oauth_portal_path(resource_type="api_connector", resource_id=3) == (
        "/api-connectors/3?connectOAuth=1"
    )