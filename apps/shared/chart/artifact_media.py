"""Persisted chart artifact image formats (SVG/PNG bytes)."""

from __future__ import annotations

from typing import Literal

ChartImageFormat = Literal["svg", "png"]
CHART_IMAGE_FORMAT_SVG: ChartImageFormat = "svg"
CHART_IMAGE_FORMAT_PNG: ChartImageFormat = "png"


def chart_image_media_type(fmt: ChartImageFormat) -> str:
    if fmt == CHART_IMAGE_FORMAT_SVG:
        return "image/svg+xml"
    return "image/png"
