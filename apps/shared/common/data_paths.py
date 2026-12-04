"""Tenant data-root filesystem paths (no EnvConfig; safe for sandbox-controller image)."""

from __future__ import annotations

import os

ALLOWED_LIVE_APP_ENVIRONMENTS = frozenset({"dev", "test", "prod"})


def _resolve_under_data_root(data_root: str, *parts: str) -> str:
    root_abs = os.path.abspath(data_root)
    resolved = os.path.abspath(os.path.join(root_abs, *parts))
    if resolved != root_abs and not resolved.startswith(f"{root_abs}{os.sep}"):
        raise ValueError("Invalid path resolution.")
    return resolved


def get_tenant_bash_workspace_dir(data_root: str, tenant_id: int, user_id: int) -> str:
    """Persistent bash workspace: {data_root}/tenants/tenant_{id}/workspace/user_{user_id}/."""
    return _resolve_under_data_root(
        data_root,
        "tenants",
        f"tenant_{tenant_id}",
        "workspace",
        f"user_{user_id}",
    )


def get_skill_packages_dir(data_root: str) -> str:
    """Shared skill package cache root: {data_root}/skill-packages/."""
    return _resolve_under_data_root(data_root, "skill-packages")


def get_tenant_skills_dir(data_root: str, tenant_id: int) -> str:
    """Tenant-scoped skills directory: {data_root}/tenants/tenant_{id}/skills/."""
    return _resolve_under_data_root(data_root, "tenants", f"tenant_{tenant_id}", "skills")


def get_tenant_skill_packages_dir(data_root: str, tenant_id: int) -> str:
    """Tenant-scoped skill package cache: {data_root}/tenants/tenant_{id}/skill-packages/."""
    return _resolve_under_data_root(data_root, "tenants", f"tenant_{tenant_id}", "skill-packages")


def get_personal_skills_dir(data_root: str, tenant_id: int, user_id: int) -> str:
    """Personal skills directory: {data_root}/tenants/tenant_{id}/workspace/user_{uid}/skills/."""
    return _resolve_under_data_root(
        data_root,
        "tenants",
        f"tenant_{tenant_id}",
        "workspace",
        f"user_{user_id}",
        "skills",
    )
