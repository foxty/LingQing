"""Object store keys for tenant document bytes (tenant documents scope)."""

from __future__ import annotations

import re
from pathlib import Path

from apps.shared.common.object_key_layout import (
    DISK_TENANT_DIR_PREFIX,
    SCOPE_DOCUMENTS,
    TENANTS_SEGMENT,
    parse_tenant_id_from_token,
    tenant_scope_object_key,
)

_TENANT_DOCUMENTS_PATH = re.compile(
    rf"(?:^|/){TENANTS_SEGMENT}/{DISK_TENANT_DIR_PREFIX}(?P<tenant_id>\d+)/{SCOPE_DOCUMENTS}/(?P<rel>.+)$",
    re.IGNORECASE,
)


def document_object_key(*, tenant_id: int, relative_key: str) -> str:
    return tenant_scope_object_key(
        tenant_id=tenant_id, scope=SCOPE_DOCUMENTS, relative_key=relative_key
    )


def _parse_document_object_key(ref: str) -> tuple[int, str] | None:
    normalized = (ref or "").strip().replace("\\", "/").strip("/")
    parts = [part for part in normalized.split("/") if part]
    if len(parts) < 4 or parts[0] != TENANTS_SEGMENT or parts[2] != SCOPE_DOCUMENTS:
        return None
    tenant_id = parse_tenant_id_from_token(parts[1])
    if tenant_id is None:
        return None
    rel = "/".join(parts[3:])
    if not rel:
        return None
    return tenant_id, rel


def resolve_document_object_key(tenant_id: int, storage_ref: str) -> str:
    """Map DB-relative keys, logical object keys, or absolute paths to a document object key.

    Prefer this at application boundaries before ``FileStorage`` read/delete/exists when
    ``tenant_id`` is known. ``save()`` still returns a tenant-relative key for persistence.
    """
    if tenant_id < 1:
        raise ValueError("tenant_id must be positive")
    ref = (storage_ref or "").strip().replace("\\", "/")
    if not ref:
        raise ValueError("storage_ref must be non-empty")
    parsed = _parse_document_object_key(ref)
    if parsed is not None:
        key_tenant_id, rel = parsed
        if key_tenant_id != tenant_id:
            raise ValueError(
                f"document object key tenant t{key_tenant_id} does not match tenant_id {tenant_id}"
            )
        return document_object_key(tenant_id=tenant_id, relative_key=rel)

    path = Path(ref)
    posix = path.as_posix() if path.is_absolute() else ref
    match = _TENANT_DOCUMENTS_PATH.search(posix)
    if match:
        path_tenant_id = int(match.group("tenant_id"))
        if path_tenant_id != tenant_id:
            raise ValueError(
                f"document path tenant {path_tenant_id} does not match tenant_id {tenant_id}"
            )
        return document_object_key(tenant_id=tenant_id, relative_key=match.group("rel"))

    if path.is_absolute():
        raise ValueError(f"Cannot resolve document object key from path: {storage_ref!r}")

    return document_object_key(tenant_id=tenant_id, relative_key=ref)


def document_object_key_from_storage_ref(storage_ref: str) -> str:
    """Map a canonical object key or absolute filesystem path to a document object key.

    Relative DB keys require ``resolve_document_object_key(tenant_id, ...)``.
    """
    ref = (storage_ref or "").strip().replace("\\", "/")
    if not ref:
        raise ValueError("storage_ref must be non-empty")
    parsed = _parse_document_object_key(ref)
    if parsed is not None:
        tenant_id, rel = parsed
        return document_object_key(tenant_id=tenant_id, relative_key=rel)

    path = Path(ref)
    posix = path.as_posix() if path.is_absolute() else ref
    match = _TENANT_DOCUMENTS_PATH.search(posix)
    if match:
        tenant_id = int(match.group("tenant_id"))
        return document_object_key(tenant_id=tenant_id, relative_key=match.group("rel"))

    if path.is_absolute():
        raise ValueError(f"Cannot resolve document object key from path: {storage_ref!r}")
    raise ValueError(
        f"Tenant-relative storage keys require resolve_document_object_key(); got {storage_ref!r}"
    )

