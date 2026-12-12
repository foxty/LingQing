"""Unit tests for tool host action payloads."""

from apps.tenant_app_service.agents.tools.tool_host_actions import (
    HOST_ACTION_KIND_OPEN_URL,
    TOOL_HOST_ACTIONS_KEY,
    TOOL_HOST_ACTIONS_VERSION,
    build_open_url_host_actions,
    collect_open_url_host_actions_from_kwargs,
    open_url_host_actions,
    parse_tool_host_actions,
)


def test_build_open_url_host_actions():
    payload = build_open_url_host_actions(label="Reconnect account", url="/data-sources/1/assets?connectOAuth=1")
    assert payload["v"] == TOOL_HOST_ACTIONS_VERSION
    assert payload["actions"][0]["kind"] == HOST_ACTION_KIND_OPEN_URL
    assert payload["actions"][0]["label"] == "Reconnect account"
    assert payload["actions"][0]["url"] == "/data-sources/1/assets?connectOAuth=1"


def test_parse_and_collect_host_actions():
    wrapped = {TOOL_HOST_ACTIONS_KEY: build_open_url_host_actions(label="A", url="/a")}
    parsed = parse_tool_host_actions(wrapped)
    assert parsed is not None
    collected = collect_open_url_host_actions_from_kwargs([wrapped, wrapped])
    assert len(collected) == 1
    assert collected[0]["url"] == "/a"


def test_parse_skips_invalid_actions():
    payload = {"v": 1, "actions": [{"kind": "open_url", "label": "OK", "url": "/x"}, "not-a-dict", {}]}
    parsed = parse_tool_host_actions({TOOL_HOST_ACTIONS_KEY: payload})
    assert parsed is not None
    assert len(parsed["actions"]) == 1