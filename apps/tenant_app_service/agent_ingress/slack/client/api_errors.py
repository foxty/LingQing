"""Normalize slack-sdk errors for logging and branching."""

from __future__ import annotations

from typing import Any

from slack_sdk.errors import SlackApiError


def slack_response_dict(exc: SlackApiError) -> dict[str, Any]:
    """Normalize ``SlackApiError.response`` (dict, str, or SlackResponse) to a plain dict."""
    response = exc.response
    if isinstance(response, dict):
        return response
    if isinstance(response, str):
        return {"error": response}
    if response is None:
        return {}
    data = getattr(response, "data", None)
    if isinstance(data, dict):
        return data
    getter = getattr(response, "get", None)
    if callable(getter):
        payload: dict[str, Any] = {}
        for key in ("error", "needed", "ok"):
            try:
                value = getter(key)
            except (TypeError, KeyError, AttributeError):
                value = None
            if value is not None:
                payload[key] = value
        if payload:
            return payload
    return {"error": str(exc)}
