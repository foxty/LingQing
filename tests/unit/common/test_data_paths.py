"""Tests for apps.shared.common.data_paths."""

from __future__ import annotations

import pytest

from apps.shared.common.data_paths import (
    get_personal_skills_dir,
    get_skill_packages_dir,
    get_tenant_bash_workspace_dir,
    get_tenant_skill_packages_dir,
    get_tenant_skills_dir,
)


def test_tenant_bash_workspace_dir() -> None:
    path = get_tenant_bash_workspace_dir("/data", 3, 42)
    assert path.endswith("/data/tenants/tenant_3/workspace/user_42")
    assert path == "/data/tenants/tenant_3/workspace/user_42"


def test_skill_packages_dir() -> None:
    assert get_skill_packages_dir("/data") == "/data/skill-packages"


def test_tenant_skills_dir() -> None:
    assert get_tenant_skills_dir("/data", 7) == "/data/tenants/tenant_7/skills"


def test_tenant_skill_packages_dir() -> None:
    assert get_tenant_skill_packages_dir("/data", 7) == "/data/tenants/tenant_7/skill-packages"


def test_personal_skills_dir() -> None:
    path = get_personal_skills_dir("/data", 7, 9)
    assert path == "/data/tenants/tenant_7/workspace/user_9/skills"


def test_rejects_unsafe_data_root() -> None:
    """Paths must stay under the resolved data root (filesystem root is not allowed)."""
    with pytest.raises(ValueError, match="Invalid path resolution"):
        get_tenant_bash_workspace_dir("/", 1, 1)

