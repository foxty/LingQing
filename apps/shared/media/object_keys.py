"""Object store keys for tenant media scope (portal branding, charts, report assets)."""

from __future__ import annotations

import re
from pathlib import Path

from apps.shared.common.object_key_layout import (
    DISK_TENANT_DIR_PREFIX,
    SCOPE_MEDIA,
    TENANTS_SEGMENT,
    parse_tenant_id_from_token,
    tenant_scope_object_key,
)

_TENANT_MEDIA_PATH = re.compile(
    rf"(?:^|/){TENANTS_SEGMENT}/{DISK_TENANT_DIR_PREFIX}(?P<tenant_id>\d+)/{SCOPE_MEDIA}/(?P<rel>.+)$",
    re.IGNORECASE,
)


def media_object_key(*, tenant_id: int, relative_key: str) -> str:
    return tenant_scope_object_key(tenant_id=tenant_id, scope=SCOPE_MEDIA, relative_key=relative_key)


def portal_logo_relative_key(ext: str) -> str:
    """Tenant-relative media key for the portal chrome logo (e.g. ``logo.png``)."""
    suffix = (ext or "").strip()
    if not suffix.startswith("."):
        suffix = f".{suffix}" if suffix else ""
    if suffix not in {".png", ".jpg", ".jpeg", ".webp", ".svg"}:
        raise ValueError(f"invalid portal logo extension: {ext!r}")
    return f"logo{suffix}"


def _parse_media_object_key(ref: str) -> tuple[int, str] | None:
    normalized = (ref or "").strip().replace("\\", "/").strip("/")
    parts = [part for part in normalized.split("/") if part]
    if len(parts) < 4 or parts[0] != TENANTS_SEGMENT or parts[2] != SCOPE_MEDIA:
        return None
    tenant_id = parse_tenant_id_from_token(parts[1])
    if tenant_id is None:
        return None
    rel = "/".join(parts[3:])
    if not rel:
        return None
    return tenant_id, rel


def resolve_media_object_key(tenant_id: int, storage_ref: str) -> str:
    """Map DB-relative keys, logical object keys, or absolute paths to a media object key."""
    if tenant_id < 1:
        raise ValueError("tenant_id must be positive")
    ref = (storage_ref or "").strip().replace("\\", "/")
    if not ref:
        raise ValueError("storage_ref must be non-empty")

    parsed = _parse_media_object_key(ref)
    if parsed is not None:
        key_tenant_id, rel = parsed
        if key_tenant_id != tenant_id:
            raise ValueError(
                f"media object key tenant t{key_tenant_id} does not match tenant_id {tenant_id}"
            )
        return media_object_key(tenant_id=tenant_id, relative_key=rel)

    path = Path(ref)
    posix = path.as_posix() if path.is_absolute() else ref
    match = _TENANT_MEDIA_PATH.search(posix)
    if match:
        path_tenant_id = int(match.group("tenant_id"))
        if path_tenant_id != tenant_id:
            raise ValueError(f"media path tenant {path_tenant_id} does not match tenant_id {tenant_id}")
        return media_object_key(tenant_id=tenant_id, relative_key=match.group("rel"))

    if path.is_absolute():
        raise ValueError(f"Cannot resolve media object key from path: {storage_ref!r}")

    return media_object_key(tenant_id=tenant_id, relative_key=ref)


def legacy_portal_logo_document_object_key(tenant_id: int, relative_key: str) -> str:
    """Pre-migration logos stored under the documents scope via ``FileStorage``."""
    from apps.shared.document.object_keys import document_object_key

    return document_object_key(tenant_id=tenant_id, relative_key=relative_key)


def portal_logo_object_key_candidates(tenant_id: int, logo_path: str) -> list[str]:
    """Object keys to try when reading or deleting a portal logo (media + legacy documents)."""
    path = (logo_path or "").strip().replace("\\", "/")
    if not path:
        return []
    candidates: list[str] = [resolve_media_object_key(tenant_id, path)]
    candidates.append(legacy_portal_logo_document_object_key(tenant_id, path))
    if path.startswith("logo."):
        suffix = Path(path).suffix
        legacy_name = f"portal-logo{suffix}"
        if legacy_name != path:
            candidates.append(legacy_portal_logo_document_object_key(tenant_id, legacy_name))
    deduped: list[str] = []
    seen: set[str] = set()
    for key in candidates:
        if key not in seen:
            seen.add(key)
            deduped.append(key)
    return deduped