"""Unit tests for flat Markdown → Slack mrkdwn formatting."""

from apps.tenant_app_service.agent_ingress.slack.markdown_blocks import render_flat_slack_mrkdwn
from apps.tenant_app_service.agent_ingress.slack.slack_markdown_urls import (
    regex_mrkdwn_fallback,
    resolve_url,
)

PORTAL = "https://app.example.com"
API = "https://api.example.com"


def test_converts_bold_and_link():
    text = "See **[docs](https://example.com/docs)** for details."
    assert render_flat_slack_mrkdwn(text) == "See *<https://example.com/docs|docs>* for details."


def test_converts_heading():
    text = "## Summary\n\nDone."
    assert render_flat_slack_mrkdwn(text) == "*Summary*\n\nDone."


def test_preserves_code_block():
    text = "Run:\n```python\nprint('hi')\n```"
    assert render_flat_slack_mrkdwn(text) == "Run:\n\n```python\nprint('hi')\n```"


def test_preserves_inline_code():
    text = "Use `tenant_id` in the query."
    assert render_flat_slack_mrkdwn(text) == text


def test_simplifies_markdown_table():
    text = "| Name | Role |\n| --- | --- |\n| Ada | Admin |"
    assert render_flat_slack_mrkdwn(text) == "• Name · Role\n• Ada · Admin"


def test_plain_text_unchanged():
    text = "Hello from LingQing."
    assert render_flat_slack_mrkdwn(text) == text


def test_empty_string():
    assert render_flat_slack_mrkdwn("") == ""
    assert render_flat_slack_mrkdwn("   ") == "   "


def test_converts_markdown_image_to_chart_link():
    text = "![Daily Sales](http://localhost:8000/static/charts/chart_1.svg)"
    result = render_flat_slack_mrkdwn(text, api_origin=API)
    assert result == f"📊 <{API}/static/charts/chart_1.svg|Daily Sales>"


def test_fixes_broken_image_link_from_prior_conversion():
    text = "!</api/static/charts/chart_1.svg|Daily Sales Trend>"
    result = render_flat_slack_mrkdwn(text, api_origin=API)
    assert result == f"📊 <{API}/static/charts/chart_1.svg|Daily Sales Trend>"

    text_with_angle = "!<http://localhost:8000/static/charts/chart_1.svg|Daily Sales Trend>"
    result = render_flat_slack_mrkdwn(text_with_angle, api_origin=API)
    assert result == f"📊 <{API}/static/charts/chart_1.svg|Daily Sales Trend>"


def test_resolves_relative_report_link():
    text = "Report: </reports/2|Weekly Sales Report>"
    result = render_flat_slack_mrkdwn(text, portal_origin=PORTAL)
    assert result == f"Report: <{PORTAL}/reports/2|Weekly Sales Report>"


def test_converts_markdown_report_link():
    text = "Full report: [Weekly Sales](/reports/2)"
    result = render_flat_slack_mrkdwn(text, portal_origin=PORTAL)
    assert result == f"Full report: <{PORTAL}/reports/2|Weekly Sales>"


def test_replaces_common_emoji_shortcodes():
    text = "Done :white_check_mark: with :chart_with_downwards_trend:"
    assert render_flat_slack_mrkdwn(text) == "Done ✅ with 📉"


def test_resolve_url_maps_document_images_to_api_origin():
    image_name = "e" * 64
    path = f"/documents/1/images/{image_name}.png"
    assert resolve_url(path, portal_origin=PORTAL, api_origin=API) == f"{API}{path}"


def test_flat_mrkdwn_escapes_lone_approximate_tildes():
    text = "Ripple totals ~$59.5M across ~$62.8M family."
    expected = r"Ripple totals \~$59.5M across \~$62.8M family."
    assert render_flat_slack_mrkdwn(text) == expected


def test_regex_mrkdwn_fallback_resolves_broken_chart_without_walker():
    text = "!</api/static/charts/chart_1.svg|Daily Sales Trend>"
    assert regex_mrkdwn_fallback(text, api_origin=API) == (
        f"📊 <{API}/static/charts/chart_1.svg|Daily Sales Trend>"
    )


def test_regex_mrkdwn_fallback_resolves_slack_relative_report_link():
    text = "Report: </reports/2|Weekly Sales Report>"
    assert regex_mrkdwn_fallback(text, portal_origin=PORTAL) == (
        f"Report: <{PORTAL}/reports/2|Weekly Sales Report>"
    )