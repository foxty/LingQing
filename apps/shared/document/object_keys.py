"""Object store keys for tenant document bytes (tenant documents scope)."""

from __future__ import annotations

import re
from pathlib import Path

from apps.shared.common.object_keys import normalize_object_key_relative

_TENANT_DOCUMENTS_PATH = re.compile(
    r"(?:^|/)tenants/tenant_(?P<tenant_id>\d+)/documents/(?P<rel>.+)$",
    re.IGNORECASE,
)


def document_object_key(*, tenant_id: int, relative_key: str) -> str:
    if tenant_id < 1:
        raise ValueError("tenant_id must be positive")
    rel = normalize_object_key_relative((relative_key or "").replace("\\", "/"))
    return f"tenants/t{tenant_id}/documents/{rel}"


def document_object_key_from_storage_ref(storage_ref: str) -> str:
    """Map a resolved absolute path or tenant-relative DB key to a document object key.

    ``FileStorage.read`` / ``delete`` callers use ``resolve_storage_ref``, which yields
    an absolute path under ``.../tenants/tenant_{id}/documents/``.
    """
    ref = (storage_ref or "").strip().replace("\\", "/")
    if not ref:
        raise ValueError("storage_ref must be non-empty")
    if ref.startswith("s3://"):
        raise ValueError("ObjectStore-backed document storage cannot resolve s3:// refs")

    path = Path(ref)
    posix = path.as_posix() if path.is_absolute() else ref
    match = _TENANT_DOCUMENTS_PATH.search(posix)
    if match:
        tenant_id = int(match.group("tenant_id"))
        return document_object_key(tenant_id=tenant_id, relative_key=match.group("rel"))

    # Bare tenant-relative keys (e.g. from save() return value) are ambiguous across tenants;
    # production read paths always pass absolute refs from resolve_storage_ref().
    if path.is_absolute():
        raise ValueError(f"Cannot resolve document object key from path: {storage_ref!r}")
    raise ValueError(
        f"Tenant-relative storage keys require resolve_storage_ref() before read/delete; got {storage_ref!r}"
    )
