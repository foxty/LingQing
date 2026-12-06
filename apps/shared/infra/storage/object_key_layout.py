"""Logical key layout for the tenant ``ObjectStore`` port (not all on-disk tenant dirs).

Only ``documents``, ``media``, and ``workspace`` are addressable object keys. Other
tenant data directories (``skills``, ``skill-packages``, etc.) live under
``data_paths`` but are not part of this key namespace.

**Logical keys vs on-disk paths (do not merge without a migration).**

- **Logical object keys** (API, DB storage refs, S3 keys): ``tenants/t{tenant_id}/...`` and
  ``.../workspace/u{user_id}/...`` — see ``apps/shared/document/object_keys.py`` and
  ``apps/shared/chart/object_keys.py``. These strings are persisted (e.g. document storage
  refs); renaming to ``tenant_{id}`` / ``user_{id}`` in the key would invalidate stored keys.
- **Filesystem layout** under ``DATA_ROOT``: ``tenants/tenant_{tenant_id}/...`` and
  ``workspace/user_{user_id}/...`` — see ``apps/shared/common/data_paths.py``.

``LocalObjectStore`` maps between the two via ``parse_*_from_token`` / ``*_key_segment`` and
``DISK_*_DIR_PREFIX``. Keep both representations; unifying them requires dual-read support
and a data migration, not a constant rename.
"""

from __future__ import annotations

TENANTS_SEGMENT = "tenants"
# Logical key tokens (persisted in DB / S3), not disk directory names.
TENANT_TOKEN_PREFIX = "t"
USER_TOKEN_PREFIX = "u"
# On-disk directory name segments under DATA_ROOT.
DISK_TENANT_DIR_PREFIX = "tenant_"
DISK_USER_DIR_PREFIX = "user_"

OBJECT_STORE_SCOPES = frozenset({"documents", "media", "workspace"})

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


def workspace_key_for_user(tenant_id: int, user_id: int, *, suffix: str = "") -> str:
    base = (
        f"{TENANTS_SEGMENT}/{tenant_key_segment(tenant_id)}/workspace/"
        f"{user_key_segment(user_id)}"
    )
    if suffix:
        return f"{base}/{suffix.lstrip('/')}"
    return base