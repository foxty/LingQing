"""Media scope object keys."""

from __future__ import annotations

from apps.config import get_tenant_media_path
from apps.shared.media.object_keys import (
    media_object_key,
    portal_logo_relative_key,
    resolve_media_object_key,
)


def test_media_object_key_and_portal_logo():
    rel = portal_logo_relative_key(".png")
    assert rel == "logo.png"
    assert media_object_key(tenant_id=3, relative_key=rel) == "tenants/t3/media/logo.png"
    assert resolve_media_object_key(3, rel) == media_object_key(tenant_id=3, relative_key=rel)


def test_resolve_media_object_key_from_absolute_path():
    absolute = f"{get_tenant_media_path(2)}/logo.svg"
    assert resolve_media_object_key(2, absolute) == media_object_key(
        tenant_id=2, relative_key="logo.svg"
    )