"""Tenant data-root filesystem paths (no EnvConfig; safe for sandbox-controller image)."""

from __future__ import annotations

import os

from apps.shared.common.live_app_environment import normalize_live_app_environment


def _resolve_under_data_root(data_root: str, *parts: str) -> str:
    root_abs = os.path.abspath(data_root)
    resolved = os.path.abspath(os.path.join(root_abs, *parts))
    if resolved != root_abs and not resolved.startswith(f"{root_abs}{os.sep}"):
        raise ValueError("Invalid path resolution.")
    return resolved


def get_tenant_root_dir(data_root: str, tenant_id: int) -> str:
    """Tenant data root: {data_root}/tenants/tenant_{id}/."""
    return _resolve_under_data_root(data_root, "tenants", f"tenant_{tenant_id}")


def get_tenant_documents_dir(data_root: str, tenant_id: int) -> str:
    """Tenant documents scope: {data_root}/tenants/tenant_{id}/documents/."""
    return _resolve_under_data_root(data_root, "tenants", f"tenant_{tenant_id}", "documents")


def get_tenant_media_dir(data_root: str, tenant_id: int) -> str:
    """Tenant media scope: {data_root}/tenants/tenant_{id}/media/."""
    return _resolve_under_data_root(data_root, "tenants", f"tenant_{tenant_id}", "media")


def get_tenant_workspace_scope_dir(data_root: str, tenant_id: int) -> str:
    """All user workspaces: {data_root}/tenants/tenant_{id}/workspace/."""
    return _resolve_under_data_root(data_root, "tenants", f"tenant_{tenant_id}", "workspace")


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


def live_app_env_mount_subpath(tenant_id: int, app_id: int, environment: str) -> str:
    """Relative subpath under workspace data root for one live app environment checkout."""
    normalized = normalize_live_app_environment(environment)
    return f"tenants/tenant_{tenant_id}/apps/app_{app_id}/env/{normalized}"
