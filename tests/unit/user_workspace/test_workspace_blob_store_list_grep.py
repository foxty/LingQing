"""List and grep via UserWorkspaceBlobStore (ObjectStore-backed)."""

from __future__ import annotations

from pathlib import Path

from apps.shared.user_workspace.blob_store import UserWorkspaceBlobStore


def test_list_relative_files_and_directory_children(tmp_path: Path) -> None:
    data_root = str(tmp_path / "data")
    store = UserWorkspaceBlobStore.for_user(tenant_id=1, user_id=5, data_root=data_root)
    store.write_bytes("decks/a.html", b"<a>")
    store.write_bytes("decks/b.html", b"<b>")
    store.write_bytes("notes.md", b"# hi")

    flat = store.list_relative_files(max_files=50)
    assert set(flat["files"]) == {"decks/a.html", "decks/b.html", "notes.md"}

    children = store.list_directory_children(path_prefix="decks", max_entries=20)
    assert set(children["files"]) == {"a.html", "b.html"}
    assert children["folders"] == []

    rooted = store.list_directory_children(path_prefix="", max_entries=20)
    assert "decks" in rooted["folders"]
    assert "notes.md" in rooted["files"]


def test_grep_reads_via_object_store(tmp_path: Path) -> None:
    data_root = str(tmp_path / "data")
    store = UserWorkspaceBlobStore.for_user(tenant_id=3, user_id=1, data_root=data_root)
    store.write_bytes("find.md", b"hello FINDME token\n", content_type="text/markdown")

    result = store.grep_files(r"FINDME", allowed_suffixes=frozenset({".md"}))
    assert result["matches"][0]["path"] == "find.md"
    assert "FINDME" in result["matches"][0]["text"]
    assert result["truncated"] is False


def test_grep_truncated_when_object_enumeration_truncated(tmp_path: Path, monkeypatch) -> None:
    data_root = str(tmp_path / "data")
    store = UserWorkspaceBlobStore.for_user(tenant_id=1, user_id=1, data_root=data_root)
    monkeypatch.setattr(store, "_enumerate_object_keys", lambda _prefix: ([], True))

    result = store.grep_files(r"x", allowed_suffixes=frozenset({".md"}))
    assert result["matches"] == []
    assert result["truncated"] is True
