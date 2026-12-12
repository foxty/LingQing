"""Portal logo bytes under media scope with legacy documents fallback."""

from __future__ import annotations

from pathlib import Path

import pytest

from apps.shared.document.object_keys import document_object_key
from apps.shared.infra.storage.local_object_store import LocalObjectStore
from apps.shared.media.object_keys import media_object_key, portal_logo_relative_key
from apps.tenant_app_service.tenant.portal_branding_service import PortalBrandingService


def _logo_reader(store: LocalObjectStore) -> PortalBrandingService:
    service = PortalBrandingService.__new__(PortalBrandingService)
    service._object_store = store  # noqa: SLF001
    return service


@pytest.mark.asyncio
async def test_read_logo_legacy_documents_scope(tmp_path: Path) -> None:
    store = LocalObjectStore(data_root=str(tmp_path / "data"))
    tenant_id = 4
    legacy_bytes = b"legacy-doc-logo"
    legacy_key = document_object_key(tenant_id=tenant_id, relative_key="portal-logo.png")
    await store.put_bytes(legacy_key, legacy_bytes, content_type="image/png")

    service = _logo_reader(store)
    assert await service._read_logo_bytes(tenant_id, "portal-logo.png") == legacy_bytes


@pytest.mark.asyncio
async def test_read_logo_media_scope(tmp_path: Path) -> None:
    store = LocalObjectStore(data_root=str(tmp_path / "data"))
    tenant_id = 4
    media_bytes = b"media-logo"
    media_key = media_object_key(tenant_id=tenant_id, relative_key=portal_logo_relative_key(".png"))
    await store.put_bytes(media_key, media_bytes, content_type="image/png")

    service = _logo_reader(store)
    assert await service._read_logo_bytes(tenant_id, "logo.png") == media_bytes