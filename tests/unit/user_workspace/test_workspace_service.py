"""Tests for user workspace service (application layer, real filesystem)."""

from __future__ import annotations

from pathlib import Path

import pytest

from apps.shared.common.exceptions import ValidationError
from apps.shared.user_workspace.service import UserWorkspaceService


def _data_root(tmp_path: Path) -> str:
    return str(tmp_path / "data")


def _workspace_root(tmp_path: Path, *, tenant_id: int, user_id: int) -> Path:
    return Path(_data_root(tmp_path)) / "tenants" / f"tenant_{tenant_id}" / "workspace" / f"user_{user_id}"


def _service(tmp_path: Path, *, tenant_id: int, user_id: int) -> UserWorkspaceService:
    """Avoid ``for_actor`` + ``EnvConfig`` — other tests can mutate env/config in full suite runs."""
    return UserWorkspaceService(tenant_id=tenant_id, user_id=user_id, data_root=_data_root(tmp_path))


def test_list_grep_read_user_workspace(tmp_path: Path) -> None:
    service = _service(tmp_path, tenant_id=2, user_id=9)
    root = _workspace_root(tmp_path, tenant_id=2, user_id=9)
    root.mkdir(parents=True, exist_ok=True)
    (root / "notes.md").write_text("findme token\n", encoding="utf-8")

    listing = service.list_files()
    assert "notes.md" in listing["files"]
    assert listing["truncated"] is False

    grep_result = service.grep_files(r"findme")
    assert grep_result["matches"][0]["path"] == "notes.md"

    content = service.read_file("notes.md")
    assert "findme" in content


def test_read_file_accepts_leading_slash_path(tmp_path: Path) -> None:
    service = _service(tmp_path, tenant_id=5, user_id=5)
    service.write_file("dir/inside.txt", "ok\n")
    assert service.read_file("/dir/inside.txt") == "ok\n"


def test_write_and_patch_user_workspace(tmp_path: Path) -> None:
    service = _service(tmp_path, tenant_id=3, user_id=7)

    service.write_file("notes.md", "alpha beta gamma\n")
    assert service.read_file("notes.md") == "alpha beta gamma\n"

    service.patch_file("notes.md", "beta", "BETA")
    assert service.read_file("notes.md") == "alpha BETA gamma\n"


def test_patch_rejects_missing_text(tmp_path: Path) -> None:
    service = _service(tmp_path, tenant_id=4, user_id=4)
    service.write_file("once.txt", "solo\n")
    with pytest.raises(ValidationError, match="not found") as exc:
        service.patch_file("once.txt", "missing", "x")
    assert exc.value.details.get("code") == "USER_WORKSPACE_PATCH_TEXT_NOT_FOUND"


def test_patch_rejects_ambiguous_match(tmp_path: Path) -> None:
    root = _workspace_root(tmp_path, tenant_id=1, user_id=1)
    root.mkdir(parents=True, exist_ok=True)
    (root / "dup.txt").write_text("aa aa\n", encoding="utf-8")

    service = _service(tmp_path, tenant_id=1, user_id=1)
    with pytest.raises(ValidationError, match="exactly once"):
        service.patch_file("dup.txt", "aa", "bb")


def test_list_files_prefix_glob_and_cap(tmp_path: Path) -> None:
    service = _service(tmp_path, tenant_id=6, user_id=6)
    service.write_file("scripts/a.js", "// a\n")
    service.write_file("scripts/b.js", "// b\n")
    service.write_file("notes.md", "# n\n")

    scoped = service.list_files(path_prefix="scripts")
    assert set(scoped["files"]) == {"scripts/a.js", "scripts/b.js"}

    js_only = service.list_files(name_glob="*.js")
    assert set(js_only["files"]) == {"scripts/a.js", "scripts/b.js"}

    capped = service.list_files(max_files=1)
    assert len(capped["files"]) == 1
    assert capped["truncated"] is True
    assert capped["total_matched"] >= 3


def test_list_files_with_glob_uses_recursive_flat_paths(tmp_path: Path) -> None:
    service = _service(tmp_path, tenant_id=8, user_id=8)
    service.write_file("threads/sales-deck/index.html", "<html></html>")
    service.write_file("notes.md", "# n\n")

    listing = service.list_files(name_glob="*.html", immediate=True)
    assert listing["mode"] == "search"
    assert listing["files"] == ["threads/sales-deck/index.html"]
    assert "folders" not in listing

    empty = service.list_files(name_glob="asdfa", immediate=True)
    assert empty["files"] == []


def test_list_files_immediate_returns_top_level_folders(tmp_path: Path) -> None:
    service = _service(tmp_path, tenant_id=7, user_id=7)
    service.write_file("threads/sales-deck/index.html", "<html></html>")
    service.write_file("notes.md", "# n\n")

    listing = service.list_files(immediate=True)
    assert listing["mode"] == "browse"
    assert "threads" in listing["folders"]
    assert "notes.md" in listing["files"]
    assert listing["truncated"] is False


def test_grep_rejects_invalid_pattern(tmp_path: Path) -> None:
    service = UserWorkspaceService(tenant_id=1, user_id=1, data_root=str(tmp_path))
    with pytest.raises(ValidationError, match="Invalid regex"):
        service.grep_files("(")
