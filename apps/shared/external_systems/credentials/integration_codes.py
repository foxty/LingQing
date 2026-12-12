"""Stable integration credential error codes (HTTP + agent tools)."""

from __future__ import annotations

from typing import Final

from apps.shared.common.domain.types import RESOURCE_TYPE_API_CONNECTOR, RESOURCE_TYPE_DATA_SOURCE

INTEGRATION_NOT_CONNECTED: Final = "INTEGRATION_NOT_CONNECTED"
INTEGRATION_RECONNECT_REQUIRED: Final = "INTEGRATION_RECONNECT_REQUIRED"
INTEGRATION_CREDENTIAL_EXPIRED: Final = "INTEGRATION_CREDENTIAL_EXPIRED"
INTEGRATION_OAUTH_CONFIG_INVALID: Final = "INTEGRATION_OAUTH_CONFIG_INVALID"

INTEGRATION_USER_ACTION_CODES: frozenset[str] = frozenset(
    {
        INTEGRATION_NOT_CONNECTED,
        INTEGRATION_RECONNECT_REQUIRED,
        INTEGRATION_CREDENTIAL_EXPIRED,
    }
)


def integration_portal_connection_path(*, resource_type: str, resource_id: int) -> str:
    if resource_type == RESOURCE_TYPE_DATA_SOURCE:
        return f"/data-sources/{resource_id}/assets"
    if resource_type == RESOURCE_TYPE_API_CONNECTOR:
        return f"/api-connectors/{resource_id}"
    raise ValueError(f"Unknown integration resource_type: {resource_type!r}")


def integration_user_action_for_code(code: str | None) -> str | None:
    if code == INTEGRATION_NOT_CONNECTED:
        return "connect"
    if code in {INTEGRATION_RECONNECT_REQUIRED, INTEGRATION_CREDENTIAL_EXPIRED}:
        return "reconnect"
    return None
