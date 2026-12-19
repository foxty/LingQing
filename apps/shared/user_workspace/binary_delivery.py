"""Spool connector (or other) binary payloads into a user workspace path."""

from __future__ import annotations

from apps.shared.common.domain.actor import ActorContext
from apps.shared.external_systems.api_connector.http_body import BinaryHttpBody
from apps.shared.user_workspace.service import UserWorkspaceService


def spool_binary_to_user_workspace(
    body: BinaryHttpBody,
    *,
    actor: ActorContext,
    workspace_path: str,
) -> dict[str, str | int]:
    """Write ``body`` under ``workspace_path`` for the given user (any allowed relative path)."""
    service = UserWorkspaceService.for_actor(tenant_id=actor.tenant_id, user_id=actor.user_id)
    return service.write_binary_file(workspace_path, body.data)
