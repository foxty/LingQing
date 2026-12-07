"""Chart artifact bytes via ``ObjectStore``."""

from __future__ import annotations

from apps.shared.chart.artifact_media import CHART_IMAGE_FORMAT_SVG, ChartImageFormat
from apps.shared.chart.object_keys import chart_artifact_object_key
from apps.shared.infra.storage.factory import get_object_store
from apps.shared.infra.storage.local_object_store import ObjectNotFoundError
from apps.shared.infra.storage.object_store import ObjectStore


class ChartBlobStore:
    def __init__(self, store: ObjectStore, *, tenant_id: int) -> None:
        self._store = store
        self._tenant_id = tenant_id

    async def write_pair(self, chart_id: int, *, svg_bytes: bytes, png_bytes: bytes) -> None:
        await self._store.put_bytes(
            chart_artifact_object_key(tenant_id=self._tenant_id, chart_id=chart_id, filename="chart.svg"),
            svg_bytes,
            content_type="image/svg+xml",
        )
        await self._store.put_bytes(
            chart_artifact_object_key(tenant_id=self._tenant_id, chart_id=chart_id, filename="chart.png"),
            png_bytes,
            content_type="image/png",
        )

    async def read_image(self, chart_id: int, *, fmt: ChartImageFormat) -> bytes | None:
        filename = "chart.svg" if fmt == CHART_IMAGE_FORMAT_SVG else "chart.png"
        key = chart_artifact_object_key(tenant_id=self._tenant_id, chart_id=chart_id, filename=filename)
        try:
            return await self._store.get_bytes(key)
        except (ObjectNotFoundError, FileNotFoundError):
            return None


def get_chart_blob_store(tenant_id: int) -> ChartBlobStore:
    return ChartBlobStore(get_object_store(), tenant_id=tenant_id)
