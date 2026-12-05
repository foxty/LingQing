"""Local ``list_keys`` prefix semantics aligned with logical key layout."""

from __future__ import annotations

from pathlib import Path

import pytest

from apps.shared.infra.storage.local_object_store import LocalObjectStore

_PREFIX_CASES = [
    ("tenants/t1", "tenants/t1/workspace/u5/decks/index.html"),
    ("tenants/t1/documents", "tenants/t1/documents/a/b.txt"),
    ("tenants/t1/media", "tenants/t1/media/charts/1/chart.png"),
    ("tenants/t1/workspace", "tenants/t1/workspace/u5/decks/index.html"),
    ("tenants/t1/workspace/u5", "tenants/t1/workspace/u5/decks/index.html"),
    ("tenants/t1/workspace/u5/decks", "tenants/t1/workspace/u5/decks/index.html"),
]


@pytest.mark.asyncio
@pytest.mark.parametrize(("prefix", "object_key"), _PREFIX_CASES)
async def test_local_list_keys_finds_object_under_prefix(
    prefix: str, object_key: str, tmp_path: Path
) -> None:
    data_root = str(tmp_path / "data")
    store = LocalObjectStore(data_root=data_root)
    await store.put_bytes(object_key, b"payload")

    result = await store.list_keys(prefix, max_keys=50)
    assert object_key in result.keys