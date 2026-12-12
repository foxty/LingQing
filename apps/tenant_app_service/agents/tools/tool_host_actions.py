"""Structured host actions on tool messages (workbench, Slack, …)."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any, Literal, NotRequired, TypedDict, TypeGuard

TOOL_HOST_ACTIONS_KEY = "tool_host_actions"
TOOL_HOST_ACTIONS_VERSION = 1

HOST_ACTION_KIND_OPEN_URL = "open_url"


class ToolHostActionDict(TypedDict):
    kind: str
    label: str
    url: NotRequired[str]


class ToolHostActionsEnvelope(TypedDict, total=False):
    v: int
    actions: list[ToolHostActionDict]


class OpenUrlHostAction(TypedDict):
    kind: Literal["open_url"]
    label: str
    url: str


def _is_mapping(value: object) -> TypeGuard[Mapping[str, object]]:
    return isinstance(value, Mapping)


def _parse_action(raw: object) -> ToolHostActionDict | None:
    if not isinstance(raw, dict):
        return None
    kind = raw.get("kind")
    label = raw.get("label")
    if not isinstance(kind, str) or not isinstance(label, str):
        return None
    action: ToolHostActionDict = {"kind": kind, "label": label}
    url = raw.get("url")
    if isinstance(url, str):
        action["url"] = url
    return action


def parse_tool_host_actions(kwargs: Mapping[str, Any] | None) -> ToolHostActionsEnvelope | None:
    if not kwargs:
        return None
    raw = kwargs.get(TOOL_HOST_ACTIONS_KEY)
    if not isinstance(raw, dict):
        return None
    actions_raw = raw.get("actions")
    if not isinstance(actions_raw, list):
        return None
    normalized: list[ToolHostActionDict] = []
    for item in actions_raw:
        parsed = _parse_action(item)
        if parsed is not None:
            normalized.append(parsed)
    if not normalized:
        return None
    envelope: ToolHostActionsEnvelope = {"actions": normalized}
    version = raw.get("v")
    if isinstance(version, int):
        envelope["v"] = version
    return envelope


def open_url_host_actions(payload: ToolHostActionsEnvelope | Mapping[str, Any] | None) -> list[OpenUrlHostAction]:
    if not payload or not _is_mapping(payload):
        return []
    result: list[OpenUrlHostAction] = []
    actions = payload.get("actions") if isinstance(payload, Mapping) else None
    if not isinstance(actions, list):
        return []
    for item in actions:
        action = _parse_action(item)
        if action is None or action.get("kind") != HOST_ACTION_KIND_OPEN_URL:
            continue
        url = action.get("url")
        label = action["label"].strip()
        if isinstance(url, str) and url.strip() and label:
            result.append(
                {"kind": HOST_ACTION_KIND_OPEN_URL, "label": label, "url": url.strip()},
            )
    return result


def collect_open_url_host_actions_from_kwargs(
    kwargs_list: list[Mapping[str, Any] | None],
) -> list[OpenUrlHostAction]:
    """Deduped ``open_url`` host actions from tool message kwargs (Slack, workbench)."""
    seen: set[str] = set()
    collected: list[OpenUrlHostAction] = []
    for kwargs in kwargs_list:
        for action in open_url_host_actions(parse_tool_host_actions(kwargs)):
            key = f"{action['kind']}|{action['url']}|{action['label']}"
            if key in seen:
                continue
            seen.add(key)
            collected.append(action)
    return collected


def build_open_url_host_actions(*, label: str, url: str) -> ToolHostActionsEnvelope:
    return {
        "v": TOOL_HOST_ACTIONS_VERSION,
        "actions": [
            {
                "kind": HOST_ACTION_KIND_OPEN_URL,
                "label": label,
                "url": url,
            }
        ],
    }
