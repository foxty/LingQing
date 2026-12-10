"""Slack Block Kit rendering for ``tool_host_actions`` on agent replies."""

from __future__ import annotations

from typing import Any

from apps.shared.infra.logging import get_logger
from apps.tenant_app_service.agent_ingress.slack.slack_markdown_urls import (
    _join_origin,
    _rewrite_localhost_origin,
    _slack_link,
)

logger = get_logger(__name__)

TOOL_HOST_ACTIONS_BLOCK_ID = "tool_host_actions"
_SLACK_MAX_BUTTONS = 5


def _is_slack_button_url(url: str) -> bool:
    return url.startswith(("http://", "https://"))


def resolve_open_url_for_slack_button(*, url: str, portal_origin: str | None) -> str | None:
    """Absolute http(s) URL for Slack link buttons, or None when not deliverable."""
    cleaned = url.strip()
    if not cleaned:
        return None
    if cleaned.startswith(("http://", "https://")):
        resolved = _rewrite_localhost_origin(cleaned, api_origin=None, portal_origin=portal_origin)
        return resolved if _is_slack_button_url(resolved) else None
    if cleaned.startswith("/"):
        absolute = _join_origin(portal_origin, cleaned)
        return absolute if _is_slack_button_url(absolute) else None
    return None


def build_tool_host_actions_block(
    actions: list[dict[str, str]],
    *,
    portal_origin: str | None,
) -> dict[str, Any] | None:
    elements: list[dict[str, Any]] = []
    for action in actions[:_SLACK_MAX_BUTTONS]:
        if action.get("kind") != "open_url":
            continue
        url = resolve_open_url_for_slack_button(url=str(action.get("url") or ""), portal_origin=portal_origin)
        if not url or not url.startswith("https://"):
            continue
        label = str(action.get("label") or "Open").strip() or "Open"
        elements.append(
            {
                "type": "button",
                "text": {"type": "plain_text", "text": label[:75], "emoji": False},
                "url": url,
            }
        )
    if not elements:
        if actions:
            logger.warning(
                "Slack tool host actions dropped: could not resolve portal URL (portal_origin=%s)",
                portal_origin,
            )
        return None
    return {
        "type": "actions",
        "block_id": TOOL_HOST_ACTIONS_BLOCK_ID,
        "elements": elements,
    }


def append_open_url_host_actions_for_slack(
    blocks: list[dict[str, Any]],
    actions: list[dict[str, str]],
    *,
    portal_origin: str | None,
) -> list[dict[str, Any]]:
    """Append one CTA surface: ``https`` link buttons, else mrkdwn links for ``http`` / dev."""
    block = build_tool_host_actions_block(actions, portal_origin=portal_origin)
    if block:
        return [*blocks, block]
    section = build_host_action_link_section(actions, portal_origin=portal_origin)
    if section:
        return [*blocks, section]
    return blocks


def build_host_action_link_section(
    actions: list[dict[str, str]],
    *,
    portal_origin: str | None,
) -> dict[str, Any] | None:
    """Mrkdwn fallback when link buttons cannot be built (missing origin, etc.)."""
    lines: list[str] = []
    for action in actions[:_SLACK_MAX_BUTTONS]:
        if action.get("kind") != "open_url":
            continue
        url = resolve_open_url_for_slack_button(url=str(action.get("url") or ""), portal_origin=portal_origin)
        if not url:
            continue
        label = str(action.get("label") or "Open").strip() or "Open"
        lines.append(_slack_link(url, label))
    if not lines:
        return None
    return {
        "type": "section",
        "block_id": f"{TOOL_HOST_ACTIONS_BLOCK_ID}_links",
        "text": {"type": "mrkdwn", "text": "\n".join(lines)},
    }
