"""Chart title plain-text normalization for agent-supplied HTML."""

import json

import pytest

from apps.shared.chart import grid as grid_mod
from apps.shared.chart import renderer
from apps.shared.chart.grid import render_chart_grid
from apps.shared.chart.title_text import prepare_chart_title_fields, strip_chart_html_markup
from apps.shared.chart.types import ChartRenderResult


@pytest.fixture
def capture_figure(monkeypatch):
    captured: dict = {}

    def _capture(fig, title: str) -> ChartRenderResult:
        captured["fig"] = fig
        captured["title"] = title
        return ChartRenderResult(svg_bytes=b"<svg/>", png_bytes=b"\x89PNG\r\n\x1a\n", title=title)

    monkeypatch.setattr(renderer, "_plotly_figure_to_result", _capture)
    monkeypatch.setattr(grid_mod, "_plotly_figure_to_result", _capture)
    return captured


@pytest.mark.parametrize(
    "title",
    [
        "Latency < 200ms (p99 > 1%)",
        "Q1 < Q2 > Q3 revenue",
        "Orders < $50 vs > $100",
        "Churn < 2% > plan",
        "<$1k vs >$5k baskets",
        "Latency < 200ms, errors > 1%",
    ],
)
def test_strip_chart_html_markup_preserves_comparison_operators(title):
    assert strip_chart_html_markup(title) == title


def test_strip_chart_html_markup_strips_comments_and_xss_tags():
    assert strip_chart_html_markup("<!-- x --> hi") == "hi"
    assert strip_chart_html_markup("<img src=x onerror=alert(1)>") == ""
    assert strip_chart_html_markup("<b>nested</b>") == "nested"
    assert strip_chart_html_markup("&lt;b&gt;x&lt;/b&gt;") == "x"
    assert strip_chart_html_markup("Charts <b>Bold</b> title") == "Charts Bold title"


def test_strip_chart_html_markup_removes_spaced_tags():
    assert strip_chart_html_markup("Units < br > by Band") == "Units by Band"


def test_strip_chart_html_markup_removes_arbitrary_tags():
    assert strip_chart_html_markup("<b>Bold</b> and <div>weird</div>") == "Bold and weird"


def test_prepare_strips_title_and_keeps_explicit_subtitle():
    title = "Top Units by WS Price Band<br><sub>ignored when subtitle set</sub>"
    main, sub = prepare_chart_title_fields(title, subtitle="Verizon sell-in, Sep 2023 – Jun 2026")
    assert main == "Top Units by WS Price Band ignored when subtitle set"
    assert sub == "Verizon sell-in, Sep 2023 – Jun 2026"


def test_prepare_spaced_tags_become_plain_title_only():
    title = "Top Units Sold by WS Price Band < br > < sub > Verizon sell-in, Sep 2023 – Jun 2026 </sub>"
    main, sub = prepare_chart_title_fields(title)
    assert main == "Top Units Sold by WS Price Band Verizon sell-in, Sep 2023 – Jun 2026"
    assert sub is None


def test_prepare_strips_html_from_subtitle_argument():
    main, sub = prepare_chart_title_fields("Monthly Sales", subtitle="<em>All regions</em>")
    assert main == "Monthly Sales"
    assert sub == "All regions"


def test_render_chart_grid_preserves_comparison_operators_in_titles(capture_figure):
    panels = json.dumps(
        [
            {
                "chart_type": "bar",
                "title": "Q1 < Q2 > Q3",
                "x_key": "m",
                "y_key": "a",
                "row": 1,
                "col": 1,
            },
        ]
    )
    data = json.dumps([{"m": "Jan", "a": 1}])
    grid_title = "Latency < 200ms, errors > 1%"
    result = render_chart_grid(
        data=data,
        title=grid_title,
        panels=panels,
        rows=1,
        cols=1,
        subtitle="Churn < 2% > plan",
    )
    assert result.title == grid_title
    assert capture_figure["fig"].layout.title.text == f"<b>{grid_title}</b><br><sub>Churn < 2% > plan</sub>"
    assert [a.text for a in capture_figure["fig"].layout.annotations] == ["Q1 < Q2 > Q3"]
