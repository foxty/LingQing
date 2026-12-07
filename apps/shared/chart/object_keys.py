"""Object store keys for chart artifact bytes (tenant media scope)."""

from __future__ import annotations

from apps.shared.common.object_keys import normalize_object_key_relative


def chart_artifact_object_key(*, tenant_id: int, chart_id: int, filename: str) -> str:
    if tenant_id < 1:
        raise ValueError("tenant_id must be positive")
    if chart_id < 1:
        raise ValueError("chart_id must be positive")
    name = (filename or "").strip()
    if name not in {"chart.svg", "chart.png"}:
        raise ValueError("chart artifact filename must be chart.svg or chart.png")
    rel = normalize_object_key_relative(f"charts/{chart_id}/{name}")
    return f"tenants/t{tenant_id}/media/{rel}"
