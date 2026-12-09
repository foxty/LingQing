"""Workspace object key facade."""

from apps.shared.common.object_key_layout import workspace_object_key as layout_workspace_object_key
from apps.shared.user_workspace.object_keys import workspace_object_key


def test_workspace_object_key_matches_layout():
    assert workspace_object_key(tenant_id=1, user_id=5, relative_key="notes.txt") == layout_workspace_object_key(
        tenant_id=1, user_id=5, relative_key="notes.txt"
    )
