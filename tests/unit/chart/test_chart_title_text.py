"""Chart title plain-text normalization for agent-supplied HTML."""

from apps.shared.chart.title_text import prepare_chart_title_fields, strip_chart_html_markup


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