"""Logical key layout for the tenant ``ObjectStore`` port (not all on-disk tenant dirs).

Only ``documents``, ``media``, and ``workspace`` are addressable object keys. Other
tenant data directories (``skills``, ``skill-packages``, etc.) live under
``data_paths`` but are not part of this key namespace.
"""

from __future__ import annotations

TENANTS_SEGMENT = "tenants"
TENANT_TOKEN_PREFIX = "t"
USER_TOKEN_PREFIX = "u"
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