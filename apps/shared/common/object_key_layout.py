"""Logical key layout for the tenant ``ObjectStore`` port (not all on-disk tenant dirs).

Only ``documents``, ``media``, and ``workspace`` are addressable object keys. Other
tenant data directories (``skills``, ``skill-packages``, etc.) live under
``data_paths`` but are not part of this key namespace.

**Logical keys vs on-disk paths (do not merge without a migration).**

- **Logical object keys** (``FileStorage`` I/O on ObjectStore, S3 keys): ``tenants/t{tenant_id}/...``
  and ``.../workspace/u{user_id}/...`` — see ``document/object_keys.py`` and
  ``chart/object_keys.py``, ``media/object_keys.py``, and ``user_workspace/object_keys.py``.
  Document **DB** fields store
  tenant-relative segments under the documents scope; map with ``resolve_document_object_key``
  before storage I/O. Renaming key
  tokens to ``tenant_{id}`` / ``user_{id}`` would break stored S3 keys and requires migration.
- **Filesystem layout** under ``DATA_ROOT``: ``tenants/tenant_{tenant_id}/...`` and
  ``workspace/user_{user_id}/...`` — see ``apps/shared/common/data_paths.py``.

``LocalObjectStore`` maps between the two via ``parse_*_from_token`` / ``*_key_segment`` and
``DISK_*_DIR_PREFIX``. Keep both representations; unifying them requires dual-read support
and a data migration, not a constant rename.
"""

from __future__ import annotations

from apps.shared.common.object_keys import normalize_object_key_relative

TENANTS_SEGMENT = "tenants"
SCOPE_DOCUMENTS = "documents"
SCOPE_MEDIA = "media"
SCOPE_WORKSPACE = "workspace"
# Logical key tokens (persisted in DB / S3), not disk directory names.
TENANT_TOKEN_PREFIX = "t"
USER_TOKEN_PREFIX = "u"
# On-disk directory name segments under DATA_ROOT.
DISK_TENANT_DIR_PREFIX = "tenant_"
DISK_USER_DIR_PREFIX = "user_"

OBJECT_STORE_SCOPES = frozenset({SCOPE_DOCUMENTS, SCOPE_MEDIA, SCOPE_WORKSPACE})

# ``tenants/t{tenant_id}/{scope}``
MIN_KEY_SEGMENTS = 3
# ``tenants/t{tenant_id}/workspace/u{user_id}/{object...}`` (object path optional for prefix resolve)
MIN_WORKSPACE_USER_SEGMENTS = 4
MIN_WORKSPACE_OBJECT_SEGMENTS = 5


def parse_tenant_id_from_token(tenant_token: str) -> int | None:
    if not tenant_token.startswith(TENANT_TOKEN_PREFIX) or not tenant_token[1:].isdigit():
        return None
    return int(tenant_token[1:])


def parse_user_id_from_token(user_token: str) -> int | None:
    if not user_token.startswith(USER_TOKEN_PREFIX) or not user_token[1:].isdigit():
        return None
    return int(user_token[1:])


def tenant_key_segment(tenant_id: int) -> str:
    return f"{TENANT_TOKEN_PREFIX}{tenant_id}"


def user_key_segment(user_id: int) -> str:
    return f"{USER_TOKEN_PREFIX}{user_id}"


def tenant_scope_object_key(*, tenant_id: int, scope: str, relative_key: str) -> str:
    """Build ``tenants/t{tenant_id}/{scope}/{relative_key}`` for documents or media scope."""
    if tenant_id < 1:
        raise ValueError("tenant_id must be positive")
    if scope not in OBJECT_STORE_SCOPES:
        raise ValueError(f"unknown object store scope: {scope!r}")
    if scope == SCOPE_WORKSPACE:
        raise ValueError("use workspace_object_key for workspace scope")
    rel = normalize_object_key_relative((relative_key or "").replace("\\", "/"))
    return f"{TENANTS_SEGMENT}/{tenant_key_segment(tenant_id)}/{scope}/{rel}"


def workspace_object_key(*, tenant_id: int, user_id: int, relative_key: str) -> str:
    """Build ``tenants/t{tenant_id}/workspace/u{user_id}/{relative_key}``."""
    if tenant_id < 1:
        raise ValueError("tenant_id must be positive")
    if user_id < 1:
        raise ValueError("user_id must be positive")
    rel = normalize_object_key_relative((relative_key or "").replace("\\", "/"))
    return workspace_key_for_user(tenant_id, user_id, suffix=rel)


def workspace_key_for_user(tenant_id: int, user_id: int, *, suffix: str = "") -> str:
    base = (
        f"{TENANTS_SEGMENT}/{tenant_key_segment(tenant_id)}/workspace/"
        f"{user_key_segment(user_id)}"
    )
    if suffix:
        return f"{base}/{suffix.lstrip('/')}"
    return base