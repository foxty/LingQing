"""Chart blob I/O when FILE_STORAGE_TYPE=s3 (moto-backed)."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock

import boto3
import pytest
from moto import mock_aws

from apps.shared.chart.artifact_media import CHART_IMAGE_FORMAT_SVG
from apps.shared.chart.blob_store import get_chart_blob_store
from apps.shared.chart.service import ChartService
from apps.shared.infra.storage.factory import get_object_store, reset_object_store_cache
from apps.shared.infra.storage.s3_object_store import S3ObjectStore


@pytest.fixture(autouse=True)
def _clear_object_store_cache() -> None:
    reset_object_store_cache()
    yield
    reset_object_store_cache()


@pytest.fixture
def s3_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    data_root = str(tmp_path / "data")
    monkeypatch.setattr("apps.config.EnvConfig.DATA_ROOT_PATH", data_root)
    monkeypatch.setattr("apps.config.EnvConfig.FILE_STORAGE_TYPE", "s3")
    monkeypatch.setattr("apps.config.EnvConfig.S3_BUCKET", "chart-test-bucket")
    monkeypatch.setattr("apps.config.EnvConfig.S3_REGION", "us-east-1")
    monkeypatch.setattr("apps.config.EnvConfig.S3_PREFIX", "")
    monkeypatch.setattr("apps.config.EnvConfig.S3_ENDPOINT_URL", "")
    monkeypatch.setattr("apps.config.EnvConfig.OBJECT_STORAGE_ACCESS_KEY", "testing")
    monkeypatch.setattr("apps.config.EnvConfig.OBJECT_STORAGE_SECRET_KEY", "testing")
    return data_root


@pytest.mark.asyncio
async def test_get_object_store_s3_returns_s3_store(s3_env: str) -> None:
    with mock_aws():
        boto3.client("s3", region_name="us-east-1").create_bucket(Bucket="chart-test-bucket")
        store = get_object_store()
        assert isinstance(store, S3ObjectStore)
        assert get_object_store() is store


@pytest.mark.asyncio
async def test_chart_blob_store_register_and_read_under_s3(s3_env: str) -> None:
    with mock_aws():
        boto3.client("s3", region_name="us-east-1").create_bucket(Bucket="chart-test-bucket")
        charts = get_chart_blob_store(tenant_id=3)
        await charts.write_pair(11, svg_bytes=b"<svg id='s3'/>", png_bytes=b"\x89PNG")
        svg = await charts.read_image(11, fmt=CHART_IMAGE_FORMAT_SVG)
        assert svg == b"<svg id='s3'/>"


@pytest.mark.asyncio
async def test_register_chart_does_not_raise_with_s3_storage(s3_env: str, monkeypatch: pytest.MonkeyPatch) -> None:
    with mock_aws():
        boto3.client("s3", region_name="us-east-1").create_bucket(Bucket="chart-test-bucket")

        db = AsyncMock()
        chart_row = SimpleNamespace(id=7)
        link_on_create = AsyncMock()
        monkeypatch.setattr(
            "apps.shared.chart.service.ChartRepository.create",
            AsyncMock(return_value=chart_row),
        )
        monkeypatch.setattr(
            "apps.shared.chart.service.ArtifactLifecycle",
            lambda **kwargs: SimpleNamespace(link_on_create=link_on_create),
        )

        service = ChartService(tenant_id=9, db=db)
        md = await service.register_chart(
            svg_bytes=b"<svg/>",
            png_bytes=b"\x89PNG",
            owner_id=1,
            thread_id="9_1_1",
            title="S3 Chart",
        )
        assert "/charts/7/image.svg" in md
        stored = await get_chart_blob_store(9).read_image(7, fmt=CHART_IMAGE_FORMAT_SVG)
        assert stored == b"<svg/>"