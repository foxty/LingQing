"""Parity and local prefix semantics for ``list_keys``."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock

import pytest

from apps.config import get_tenant_documents_path
from apps.shared.chart.object_keys import chart_artifact_object_key
from apps.shared.common.object_key_layout import SCOPE_DOCUMENTS, SCOPE_MEDIA, tenant_key_segment, TENANTS_SEGMENT
from apps.shared.document.object_keys import document_object_key
from apps.shared.infra.storage.local_object_store import LocalObjectStore
from apps.shared.infra.storage.s3_object_store import S3ObjectStore
from apps.shared.user_workspace.object_keys import workspace_object_key

_WORKSPACE_OBJECT = workspace_object_key(tenant_id=1, user_id=5, relative_key="decks/index.html")
_DOCUMENT_OBJECT = document_object_key(tenant_id=1, relative_key="a/b.txt")
_MEDIA_OBJECT = chart_artifact_object_key(tenant_id=1, chart_id=1, filename="chart.png")
_TENANT_PREFIX = f"{TENANTS_SEGMENT}/{tenant_key_segment(1)}"

_PREFIX_CASES = [
    (_TENANT_PREFIX, _WORKSPACE_OBJECT),
    (f"{_TENANT_PREFIX}/{SCOPE_DOCUMENTS}", _DOCUMENT_OBJECT),
    (f"{_TENANT_PREFIX}/{SCOPE_MEDIA}", _MEDIA_OBJECT),
    (f"{_TENANT_PREFIX}/workspace", _WORKSPACE_OBJECT),
    (f"{_TENANT_PREFIX}/workspace/u5", _WORKSPACE_OBJECT),
    (f"{_TENANT_PREFIX}/workspace/u5/decks", _WORKSPACE_OBJECT),
]


@pytest.mark.parametrize(
    ("prefix", "max_keys", "delimiter", "scenario"),
    [
        (
            "tenants/t1/documents/1/original",
            10,
            None,
            "flat",
        ),
        (
            "tenants/t1/documents",
            10,
            "/",
            "delimiter",
        ),
    ],
)
@pytest.mark.asyncio
async def test_list_keys_local_and_s3_agree(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    prefix: str,
    max_keys: int,
    delimiter: str | None,
    scenario: str,
) -> None:
    data_root = str(tmp_path / "data")
    monkeypatch.setattr("apps.config.EnvConfig.DATA_ROOT_PATH", data_root)

    docs = Path(get_tenant_documents_path(1))
    if scenario == "flat":
        original = docs / "1" / "original"
        original.mkdir(parents=True, exist_ok=True)
        (original / "a.pdf").write_bytes(b"a")
        (original / "b.pdf").write_bytes(b"b")
        s3_response = {
            "Contents": [
                {"Key": "app/tenants/t1/documents/1/original/a.pdf"},
                {"Key": "app/tenants/t1/documents/1/original/b.pdf"},
            ],
            "IsTruncated": False,
        }
    else:
        (docs / "1").mkdir(parents=True, exist_ok=True)
        (docs / "2").mkdir(parents=True, exist_ok=True)
        s3_response = {
            "CommonPrefixes": [
                {"Prefix": "app/tenants/t1/documents/1/"},
                {"Prefix": "app/tenants/t1/documents/2/"},
            ],
            "Contents": [],
            "IsTruncated": False,
        }

    local = LocalObjectStore(data_root=data_root)
    s3_client = MagicMock()
    s3_client.list_objects_v2.return_value = s3_response
    s3 = S3ObjectStore(bucket="test-bucket", s3_client=s3_client, key_prefix="app")

    local_result = await local.list_keys(prefix, max_keys=max_keys, delimiter=delimiter)
    s3_result = await s3.list_keys(prefix, max_keys=max_keys, delimiter=delimiter)

    assert s3_result == local_result

    if scenario == "flat":
        for key in local_result.keys:
            expected = b"a" if key.endswith("a.pdf") else b"b"
            assert await local.get_bytes(key) == expected
            body = MagicMock()
            body.read.return_value = expected
            s3_client.get_object.return_value = {"Body": body}
            assert await s3.get_bytes(key) == expected


@pytest.mark.asyncio
@pytest.mark.parametrize(("prefix", "object_key"), _PREFIX_CASES)
async def test_local_list_keys_finds_object_under_prefix(
    prefix: str, object_key: str, tmp_path: Path
) -> None:
    data_root = str(tmp_path / "data")
    store = LocalObjectStore(data_root=data_root)
    payload = b"payload-bytes"
    await store.put_bytes(object_key, payload)

    result = await store.list_keys(prefix, max_keys=50)
    assert object_key in result.keys
    assert await store.get_bytes(object_key) == payload