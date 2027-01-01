"""Unit tests for user workspace filesystem operations (infra layer)."""

from __future__ import annotations

from pathlib import Path

import pytest

from apps.shared.common.exceptions import ValidationError
from apps.shared.infra.user_workspace.fs import (
    list_workspace_directory_children,
    patch_workspace_file,
    read_workspace_file,
    user_workspace_write_lock,
    write_workspace_file,
)
from apps.shared.user_workspace.domain import (
    ALLOWED_WORKSPACE_WRITE_SUFFIXES,
    DEFAULT_READ_MAX_BYTES,
    DEFAULT_WRITE_MAX_BYTES,
    normalize_workspace_relative_path,
)

_DATA_ROOT_KEY = "data_root"
_AGENT_IO = {
    "max_bytes": DEFAULT_WRITE_MAX_BYTES,
    "allowed_suffixes": ALLOWED_WORKSPACE_WRITE_SUFFIXES,
}


def _data_root(tmp_path: Path) -> str:
    return str(tmp_path / _DATA_ROOT_KEY)


def test_path_traversal_rejected(tmp_path: Path) -> None:
    data_root = _data_root(tmp_path)
    with pytest.raises(ValueError, match="outside user workspace"):
        write_workspace_file(data_root, 1, 10, "../../escape.txt", "nope", **_AGENT_IO)


def test_normalize_workspace_relative_path_rejects_parent_segments() -> None:
    with pytest.raises(ValueError, match="stay within"):
        normalize_workspace_relative_path("../user_50/secret.md")


def test_normalize_workspace_relative_path_strips_surrounding_quotes() -> None:
    path = normalize_workspace_relative_path('"threads/pa-eligibility/report.pptx"')
    assert path == "threads/pa-eligibility/report.pptx"
    assert Path(path).suffix == ".pptx"


def test_same_prefix_sibling_user_workspace_escape_rejected(tmp_path: Path) -> None:
    data_root = _data_root(tmp_path)
    write_workspace_file(data_root, 1, 50, "secret.md", "TOP SECRET user 50", **_AGENT_IO)
    with pytest.raises(ValueError, match="outside user workspace"):
        read_workspace_file(
            data_root,
            1,
            5,
            "../user_50/secret.md",
            max_bytes=DEFAULT_READ_MAX_BYTES,
            allowed_suffixes=ALLOWED_WORKSPACE_WRITE_SUFFIXES,
        )
    with pytest.raises(ValueError, match="outside user workspace"):
        write_workspace_file(data_root, 1, 5, "../user_50/evil.md", "pwned by user 5", **_AGENT_IO)
    with pytest.raises(ValueError, match="outside user workspace"):
        read_workspace_file(
            data_root,
            1,
            5,
            "../user_512/secret.md",
            max_bytes=DEFAULT_READ_MAX_BYTES,
            allowed_suffixes=ALLOWED_WORKSPACE_WRITE_SUFFIXES,
        )


def test_write_rejects_invalid_suffix(tmp_path: Path) -> None:
    data_root = _data_root(tmp_path)
    with pytest.raises(ValidationError, match="not allowed"):
        write_workspace_file(data_root, 1, 10, "notes.asp", "bad", **_AGENT_IO)
    assert ".asp" not in ALLOWED_WORKSPACE_WRITE_SUFFIXES


def test_write_rejects_oversized_content(tmp_path: Path) -> None:
    data_root = _data_root(tmp_path)
    with pytest.raises(ValidationError, match="exceeds max size") as exc:
        write_workspace_file(
            data_root,
            1,
            10,
            "big.txt",
            "x" * 20,
            max_bytes=10,
            allowed_suffixes=ALLOWED_WORKSPACE_WRITE_SUFFIXES,
        )
    assert exc.value.details.get("size", 0) > 10


def test_write_respects_per_user_lock(tmp_path: Path) -> None:
    data_root = _data_root(tmp_path)
    with user_workspace_write_lock(5, 50, timeout_seconds=1.0):
        with pytest.raises(ValidationError, match="write lock") as exc:
            write_workspace_file(
                data_root,
                5,
                50,
                "blocked.md",
                "x",
                lock_timeout_seconds=0.01,
                **_AGENT_IO,
            )
        assert exc.value.details.get("code") == "USER_WORKSPACE_WRITE_LOCK_TIMEOUT"


def test_user_workspace_paths_are_isolated(tmp_path: Path) -> None:
    data_root = _data_root(tmp_path)
    write_workspace_file(data_root, 1, 100, "secret.txt", "only-mine\n", **_AGENT_IO)
    with pytest.raises(ValidationError, match="not found"):
        read_workspace_file(
            data_root,
            1,
            101,
            "secret.txt",
            max_bytes=DEFAULT_READ_MAX_BYTES,
            allowed_suffixes=ALLOWED_WORKSPACE_WRITE_SUFFIXES,
        )


def test_patch_text_not_found_raises_code(tmp_path: Path) -> None:
    data_root = _data_root(tmp_path)
    write_workspace_file(data_root, 2, 20, "code.js", "hello\n", **_AGENT_IO)
    with pytest.raises(ValidationError, match="not found") as exc:
        patch_workspace_file(
            data_root,
            2,
            20,
            "code.js",
            "missing",
            "x",
            max_bytes=DEFAULT_READ_MAX_BYTES,
            allowed_suffixes=ALLOWED_WORKSPACE_WRITE_SUFFIXES,
        )
    assert exc.value.details.get("code") == "USER_WORKSPACE_PATCH_TEXT_NOT_FOUND"


def test_patch_not_unique_raises_code(tmp_path: Path) -> None:
    data_root = _data_root(tmp_path)
    write_workspace_file(data_root, 2, 21, "dup.txt", "aa aa\n", **_AGENT_IO)
    with pytest.raises(ValidationError, match="exactly once") as exc:
        patch_workspace_file(
            data_root,
            2,
            21,
            "dup.txt",
            "aa",
            "bb",
            max_bytes=DEFAULT_READ_MAX_BYTES,
            allowed_suffixes=ALLOWED_WORKSPACE_WRITE_SUFFIXES,
        )
    assert exc.value.details.get("code") == "USER_WORKSPACE_PATCH_NOT_UNIQUE"


def test_directory_children_lists_sibling_folders(tmp_path: Path) -> None:
    data_root = _data_root(tmp_path)
    root = Path(data_root) / "tenants" / "tenant_1" / "workspace" / "user_2"
    (root / "threads" / "sales-deck").mkdir(parents=True)
    (root / "threads" / "sales-deck" / "index.html").write_text("<html></html>", encoding="utf-8")
    (root / "lingqing-pr-analysis").mkdir(parents=True)

    listing = list_workspace_directory_children(data_root, 1, 2, max_entries=50)
    assert "threads" in listing["folders"]
    assert "lingqing-pr-analysis" in listing["folders"]
    assert ".DS_Store" not in listing["files"]


def test_patch_roundtrip(tmp_path: Path) -> None:
    data_root = _data_root(tmp_path)
    write_workspace_file(data_root, 3, 30, "edit.md", "before AFTER after\n", **_AGENT_IO)
    out = patch_workspace_file(
        data_root,
        3,
        30,
        "edit.md",
        "AFTER",
        "done",
        max_bytes=DEFAULT_READ_MAX_BYTES,
        allowed_suffixes=ALLOWED_WORKSPACE_WRITE_SUFFIXES,
    )
    assert out.get("patched") is True
    assert (
        read_workspace_file(
            data_root,
            3,
            30,
            "edit.md",
            max_bytes=DEFAULT_READ_MAX_BYTES,
            allowed_suffixes=ALLOWED_WORKSPACE_WRITE_SUFFIXES,
        )
        == "before done after\n"
    )