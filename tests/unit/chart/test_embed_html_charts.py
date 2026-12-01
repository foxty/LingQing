"""Chart embed detection in HTML reports."""

from apps.shared.chart.embed import embedded_chart_ids_from_html


def test_embedded_chart_ids_from_html_img_src() -> None:
    html = '<img src="/charts/12/image.svg" alt="chart">'
    assert embedded_chart_ids_from_html(html) == [12]