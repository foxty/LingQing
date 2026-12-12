"""Slack Block Kit for tool host actions."""

from apps.tenant_app_service.agent_ingress.slack.host_action_blocks import (
    append_open_url_host_actions_for_slack,
    build_host_action_link_section,
    build_tool_host_actions_block,
    resolve_open_url_for_slack_button,
)
from apps.tenant_app_service.agent_ingress.slack.turn_duration import apply_turn_footer_to_outbound
from apps.tenant_app_service.agents.tools.tool_host_actions import (
    TOOL_HOST_ACTIONS_KEY,
    collect_open_url_host_actions_from_kwargs,
)


def test_resolve_open_url_for_slack_button_allows_http_origin():
    url = resolve_open_url_for_slack_button(
        url="/data-sources/1",
        portal_origin="http://localhost:5173",
    )
    assert url == "http://localhost:5173/data-sources/1"


def test_resolve_open_url_for_slack_button_joins_portal_origin():
    url = resolve_open_url_for_slack_button(
        url="/data-sources/7/assets?connectOAuth=1",
        portal_origin="https://app.example.com",
    )
    assert url == "https://app.example.com/data-sources/7/assets?connectOAuth=1"


def test_build_tool_host_actions_block_open_url():
    block = build_tool_host_actions_block(
        [{"kind": "open_url", "label": "Reconnect account", "url": "/api-connectors/3?connectOAuth=1"}],
        portal_origin="https://app.example.com",
    )
    assert block is not None
    assert block["type"] == "actions"
    assert block["elements"][0]["url"].endswith("/api-connectors/3?connectOAuth=1")
    assert block["elements"][0]["text"]["text"] == "Reconnect account"


def test_collect_open_url_host_actions_dedupes():
    payload = {
        "v": 1,
        "actions": [{"kind": "open_url", "label": "Reconnect", "url": "/data-sources/1"}],
    }
    kwargs = [{TOOL_HOST_ACTIONS_KEY: payload}, {TOOL_HOST_ACTIONS_KEY: payload}]
    actions = collect_open_url_host_actions_from_kwargs(kwargs)
    assert len(actions) == 1


def test_build_host_action_link_section_when_origin_missing():
    section = build_host_action_link_section(
        [{"kind": "open_url", "label": "Reconnect", "url": "/data-sources/1"}],
        portal_origin=None,
    )
    assert section is None


def test_append_open_url_host_actions_https_uses_link_buttons():
    blocks = append_open_url_host_actions_for_slack(
        [],
        [{"kind": "open_url", "label": "Reconnect", "url": "/data-sources/1"}],
        portal_origin="https://app.example.com",
    )
    assert len(blocks) == 1
    assert blocks[0]["type"] == "actions"
    assert blocks[0]["block_id"] == "tool_host_actions"


def test_append_open_url_host_actions_http_uses_mrkdwn_links():
    blocks = append_open_url_host_actions_for_slack(
        [],
        [{"kind": "open_url", "label": "Reconnect", "url": "/data-sources/1"}],
        portal_origin="http://localhost:5173",
    )
    assert blocks[0]["type"] == "section"
    assert blocks[0]["block_id"] == "tool_host_actions_links"


def test_apply_turn_footer_inserts_host_actions_before_feedback():
    content = [{"type": "section", "text": {"type": "mrkdwn", "text": "Hello"}}]
    actions = [{"kind": "open_url", "label": "Reconnect", "url": "/data-sources/1"}]
    _, blocks = apply_turn_footer_to_outbound(
        text="Hello",
        blocks=content,
        message_id="msg-1",
        open_url_host_actions=actions,
        portal_origin="https://app.example.com",
    )
    assert blocks[0]["type"] == "section"
    assert blocks[1]["block_id"] == "tool_host_actions"
    assert blocks[2]["type"] == "actions"
    assert str(blocks[2]["block_id"]).startswith("feedback_")