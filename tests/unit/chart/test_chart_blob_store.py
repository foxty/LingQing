"""ChartBlobStore with LocalObjectStore."""

from __future__ import annotations

from pathlib import Path

import pytest

from apps.shared.chart.blob_store import ChartBlobStore
from apps.shared.chart.artifact_media import CHART_IMAGE_FORMAT_PNG, CHART_IMAGE_FORMAT_SVG
from apps.shared.infra.storage.local_object_store import LocalObjectStore


@pytest.mark.asyncio
async def test_chart_blob_store_write_and_read(tmp_path: Path) -> None:
    data_root = str(tmp_path / "data")
    store = LocalObjectStore(data_root=data_root)
    charts = ChartBlobStore(store, tenant_id=5)

    await charts.write_pair(99, svg_bytes=b"<svg/>", png_bytes=b"\x89PNG")
    svg = await charts.read_image(99, fmt=CHART_IMAGE_FORMAT_SVG)
    assert svg == b"<svg/>"
    png = await charts.read_image(99, fmt=CHART_IMAGE_FORMAT_PNG)
    assert png == b"\x89PNG"


@pytest.mark.asyncio
async def test_chart_blob_store_read_missing_returns_none(tmp_path: Path) -> None:
    store = LocalObjectStore(data_root=str(tmp_path / "data"))
    charts = ChartBlobStore(store, tenant_id=1)
    assert await charts.read_image(404, fmt=CHART_IMAGE_FORMAT_SVG) is None