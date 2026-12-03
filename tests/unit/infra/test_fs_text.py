"""Tests for apps.shared.infra.fs_text."""

from __future__ import annotations

from pathlib import Path

import pytest

from apps.shared.infra.fs_text import (
    DEFAULT_GREP_MAX_FILE_BYTES,
    DEFAULT_GREP_MAX_MATCHES,
    grep_files_under_root,
    list_relative_files,
    list_scoped_relative_files,
    resolve_path_under_root,
)
from apps.shared.user_workspace.domain import relative_path_matches_glob


def _resolve_under(root: Path, rel: str) -> Path:
    return resolve_path_under_root(root, rel, root_label="root")


def test_grep_finds_match_and_truncates(tmp_path: Path) -> None:
    root = tmp_path / "ws"
    root.mkdir()
    (root / "a.txt").write_text("hello world\n", encoding="utf-8")
    (root / "b.txt").write_text("hello again\n", encoding="utf-8")

    result = grep_files_under_root(
        root,
        ["a.txt", "b.txt"],
        "hello",
        resolve_relative=_resolve_under,
        max_matches=1,
        allowed_suffixes=frozenset({".txt"}),
    )
    assert result["truncated"] is True
    assert len(result["matches"]) == 1


def test_grep_skips_non_utf8_text(tmp_path: Path) -> None:
    root = tmp_path / "ws"
    root.mkdir()
    # emulate macOS .DS_Store (extensionless, allowed suffix "")
    (root / ".DS_Store").write_bytes(bytes([0xFF] * 1200))
    (root / "deck.html").write_text('<div class="slide"></div>\n', encoding="utf-8")

    result = grep_files_under_root(
        root,
        [".DS_Store", "deck.html"],
        'class="slide"',
        resolve_relative=_resolve_under,
        allowed_suffixes=frozenset({".html", ""}),
        max_matches=DEFAULT_GREP_MAX_MATCHES,
    )
    assert result["matches"] == [{"path": "deck.html", "line": 1, "text": '<div class="slide"></div>'}]


def test_grep_skips_suffix_and_oversized(tmp_path: Path) -> None:
    root = tmp_path / "ws"
    root.mkdir()
    (root / "ok.py").write_text("needle\n", encoding="utf-8")
    (root / "skip.bin").write_text("needle\n", encoding="utf-8")
    big = root / "big.py"
    big.write_bytes(b"x" * (DEFAULT_GREP_MAX_FILE_BYTES + 1))

    result = grep_files_under_root(
        root,
        ["ok.py", "skip.bin", "big.py"],
        "needle",
        resolve_relative=_resolve_under,
        allowed_suffixes=frozenset({".py"}),
        max_matches=DEFAULT_GREP_MAX_MATCHES,
    )
    assert result["matches"] == [{"path": "ok.py", "line": 1, "text": "needle"}]


def test_relative_path_matches_glob_basename_substring_and_pattern(tmp_path: Path) -> None:
    assert relative_path_matches_glob("threads/sales-deck/index.html", "*.html")
    assert relative_path_matches_glob("threads/sales-deck/index.html", "sales-deck")
    assert not relative_path_matches_glob("threads/sales-deck/index.html", "asdfa")
    assert relative_path_matches_glob("threads/sales-deck/index.html", "*deck*")


def test_list_scoped_relative_files_search_returns_flat_paths(tmp_path: Path) -> None:
    root = tmp_path / "ws"
    (root / "threads" / "sales-deck").mkdir(parents=True)
    (root / "threads" / "sales-deck" / "index.html").write_text("<html></html>", encoding="utf-8")
    (root / "notes.md").write_text("# x", encoding="utf-8")

    html_hits = list_scoped_relative_files(root, name_glob="*.html", max_files=50)
    assert html_hits["files"] == ["threads/sales-deck/index.html"]

    none_hits = list_scoped_relative_files(root, name_glob="asdfa", max_files=50)
    assert none_hits["files"] == []


def test_resolve_path_under_root_and_list_files(tmp_path: Path) -> None:
    root = tmp_path / "ws"
    (root / "a").mkdir(parents=True)
    (root / "a" / "f.txt").write_text("x", encoding="utf-8")
    assert list_relative_files(root) == ["a/f.txt"]
    resolved = resolve_path_under_root(root, "a/f.txt", root_label="ws")
    assert resolved.name == "f.txt"
    with pytest.raises(ValueError, match="outside ws"):
        resolve_path_under_root(root, "../../etc/passwd", root_label="ws")


def test_resolve_path_under_root_rejects_same_prefix_sibling_user_dirs(tmp_path: Path) -> None:
    workspace = tmp_path / "tenants" / "tenant_1" / "workspace"
    user_5 = workspace / "user_5"
    user_50 = workspace / "user_50"
    user_5.mkdir(parents=True)
    user_50.mkdir(parents=True)
    (user_50 / "secret.txt").write_text("TOP SECRET user 50", encoding="utf-8")

    with pytest.raises(ValueError, match="outside"):
        resolve_path_under_root(user_5, "../user_50/secret.txt", root_label="user workspace")


def test_resolve_path_under_root_rejects_same_prefix_sibling_tenant_dirs(tmp_path: Path) -> None:
    tenants = tmp_path / "tenants"
    tenant_1 = tenants / "tenant_1"
    tenant_12 = tenants / "tenant_12"
    victim = tenant_12 / "workspace" / "user_3"
    tenant_1.mkdir(parents=True)
    victim.mkdir(parents=True)
    (victim / "secret.txt").write_text("cross-tenant", encoding="utf-8")

    with pytest.raises(ValueError, match="outside"):
        resolve_path_under_root(tenant_1, "../tenant_12/workspace/user_3/secret.txt", root_label="tenant")


def test_write_utf8_file_atomic_roundtrip(tmp_path: Path) -> None:
    from apps.shared.infra.fs_text import write_utf8_file_atomic

    target = tmp_path / "out" / "hello.txt"
    write_utf8_file_atomic(target, "line\n")
    assert target.read_text(encoding="utf-8") == "line\n"


def test_grep_rejects_empty_or_invalid_pattern(tmp_path: Path) -> None:
    root = tmp_path / "ws"
    root.mkdir()
    with pytest.raises(ValueError, match="pattern must not be empty"):
        grep_files_under_root(root, [], "  ", resolve_relative=_resolve_under)
    with pytest.raises(ValueError, match="Invalid regex"):
        grep_files_under_root(root, [], "(", resolve_relative=_resolve_under)