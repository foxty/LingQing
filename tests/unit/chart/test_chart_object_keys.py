"""Chart object key layout."""

from __future__ import annotations

import pytest

from apps.shared.chart.object_keys import chart_artifact_object_key
from apps.shared.common.object_key_layout import SCOPE_MEDIA, tenant_scope_object_key


def test_chart_artifact_object_key() -> None:
    key = chart_artifact_object_key(tenant_id=9, chart_id=42, filename="chart.svg")
    assert key == tenant_scope_object_key(
        tenant_id=9, scope=SCOPE_MEDIA, relative_key="charts/42/chart.svg"
    )


@pytest.mark.parametrize(
    ("kwargs", "match"),
    [
        ({"tenant_id": 0, "chart_id": 1, "filename": "chart.svg"}, "tenant_id"),
        ({"tenant_id": 1, "chart_id": 0, "filename": "chart.svg"}, "chart_id"),
        ({"tenant_id": 1, "chart_id": 1, "filename": "chart.jpg"}, "chart.svg or chart.png"),
    ],
)
def test_chart_artifact_object_key_rejects_invalid_input(kwargs, match: str) -> None:
    with pytest.raises(ValueError, match=match):
        chart_artifact_object_key(**kwargs)