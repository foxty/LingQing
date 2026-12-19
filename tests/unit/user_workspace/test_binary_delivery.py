"""Shared binary spool into user workspace."""

import pytest

from apps.shared.common.domain.actor import ActorContext
from apps.shared.external_systems.api_connector.http_body import BinaryHttpBody
from apps.shared.user_workspace.binary_delivery import spool_binary_to_user_workspace


def test_spool_writes_under_chosen_path(tmp_path, monkeypatch):
    monkeypatch.setattr(
        "apps.shared.user_workspace.service.EnvConfig.DATA_ROOT_PATH",
        str(tmp_path),
    )
    actor = ActorContext(tenant_id=1, user_id=10, user_role="member")
    body = BinaryHttpBody(content_type="application/octet-stream", data=b"PK")
    result = spool_binary_to_user_workspace(
        body,
        actor=actor,
        workspace_path="scripts/pkg/data.xlsx",
    )
    assert result["path"] == "scripts/pkg/data.xlsx"