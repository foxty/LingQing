"""Unit tests for S3ObjectStore (mocked boto3 client)."""

from __future__ import annotations

from io import BytesIO
from unittest.mock import MagicMock

import pytest

from apps.config import EnvConfig
from apps.shared.infra.storage.local_object_store import ObjectNotFoundError
from apps.shared.infra.storage.s3_object_store import S3ObjectStore


@pytest.fixture
def store() -> S3ObjectStore:
    client = MagicMock()
    return S3ObjectStore(bucket="test-bucket", s3_client=client, key_prefix="app")


def test_bucket_key_applies_prefix(store: S3ObjectStore) -> None:
    assert store.bucket_key("tenants/t1/documents/1/original/a.pdf") == ("app/tenants/t1/documents/1/original/a.pdf")


@pytest.mark.asyncio
async def test_put_and_get_bytes_roundtrip(store: S3ObjectStore) -> None:
    store._client.get_object.return_value = {"Body": MagicMock(read=MagicMock(return_value=b"hello"))}

    await store.put_bytes("tenants/t2/media/charts/3/chart.png", b"hello", content_type="image/png")
    store._client.put_object.assert_called_once()
    call = store._client.put_object.call_args.kwargs
    assert call["Bucket"] == "test-bucket"
    assert call["Key"] == "app/tenants/t2/media/charts/3/chart.png"
    assert call["Body"] == b"hello"

    payload = await store.get_bytes("tenants/t2/media/charts/3/chart.png")
    assert payload == b"hello"
    store._client.get_object.assert_called_with(
        Bucket="test-bucket",
        Key="app/tenants/t2/media/charts/3/chart.png",
    )


@pytest.mark.asyncio
async def test_get_bytes_missing_raises(store: S3ObjectStore) -> None:
    store._client.get_object.side_effect = _client_error("NoSuchKey")

    with pytest.raises(ObjectNotFoundError):
        await store.get_bytes("tenants/t1/documents/9/original/x.pdf")


@pytest.mark.asyncio
async def test_head_exists(store: S3ObjectStore) -> None:
    store._client.head_object.return_value = {"ContentLength": 12, "ETag": '"abc"'}

    meta = await store.head("tenants/t1/documents/1/original/a.pdf")
    assert meta.exists is True
    assert meta.size == 12
    assert meta.etag == "abc"


@pytest.mark.asyncio
async def test_delete_missing_returns_false(store: S3ObjectStore) -> None:
    store._client.head_object.side_effect = _client_error("404")

    assert await store.delete("tenants/t1/documents/1/original/a.pdf") is False


@pytest.mark.asyncio
async def test_list_keys_without_delimiter(store: S3ObjectStore) -> None:
    store._client.list_objects_v2.return_value = {
        "Contents": [
            {"Key": "app/tenants/t1/documents/1/original/a.pdf"},
            {"Key": "app/tenants/t1/documents/1/original/b.pdf"},
        ],
        "IsTruncated": False,
    }

    result = await store.list_keys("tenants/t1/documents/1/original", max_keys=10)

    assert result.keys == [
        "tenants/t1/documents/1/original/a.pdf",
        "tenants/t1/documents/1/original/b.pdf",
    ]
    assert result.prefixes == []
    assert result.truncated is False
    call = store._client.list_objects_v2.call_args.kwargs
    assert call["Bucket"] == "test-bucket"
    assert call["Prefix"] == "app/tenants/t1/documents/1/original"
    assert "Delimiter" not in call


@pytest.mark.asyncio
async def test_list_keys_with_delimiter(store: S3ObjectStore) -> None:
    store._client.list_objects_v2.return_value = {
        "CommonPrefixes": [
            {"Prefix": "app/tenants/t1/documents/1/"},
            {"Prefix": "app/tenants/t1/documents/2/"},
        ],
        "Contents": [],
        "IsTruncated": False,
    }

    result = await store.list_keys("tenants/t1/documents", max_keys=10, delimiter="/")

    assert result.prefixes == ["tenants/t1/documents/1/", "tenants/t1/documents/2/"]
    assert result.keys == []
    assert result.truncated is False
    call = store._client.list_objects_v2.call_args.kwargs
    assert call["Delimiter"] == "/"
    assert call["Prefix"] == "app/tenants/t1/documents/"


@pytest.mark.asyncio
async def test_presign_get(store: S3ObjectStore) -> None:
    store._client.generate_presigned_url.return_value = "https://signed.example/obj"

    url = await store.presign_get("tenants/t1/documents/1/original/a.pdf", ttl_seconds=600)
    assert url == "https://signed.example/obj"


def test_from_env_requires_bucket(monkeypatch) -> None:
    monkeypatch.setattr(EnvConfig, "S3_BUCKET", "")
    with pytest.raises(ValueError, match="S3_BUCKET"):
        S3ObjectStore.from_env()


def _client_error(code: str) -> Exception:
    exc = Exception(code)
    exc.response = {"Error": {"Code": code}}  # type: ignore[attr-defined]
    return exc
