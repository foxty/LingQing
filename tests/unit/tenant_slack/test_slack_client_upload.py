"""Tests for Slack file upload readiness polling."""

from unittest.mock import AsyncMock, MagicMock

import pytest
from slack_sdk.errors import SlackApiError

from apps.tenant_app_service.agent_ingress.slack.client import (
    _slack_response_dict,
    wait_for_slack_file_ready,
)


def test_slack_response_dict_from_slack_response_object():
    """Regression: dict(SlackResponse) raises; use .data / .get instead."""

    class _SlackResponse:
        def __init__(self, data: dict[str, str]) -> None:
            self.data = data

        def get(self, key: str, default=None):
            return self.data.get(key, default)

    exc = SlackApiError("api error", _SlackResponse({"error": "canvas_not_found", "ok": False}))
    assert _slack_response_dict(exc) == {"error": "canvas_not_found", "ok": False}


@pytest.mark.asyncio
async def test_wait_for_slack_file_ready_returns_when_mimetype_populated():
    client = MagicMock()
    pending = MagicMock(data={"file": {"id": "F1", "mimetype": "", "filetype": ""}})
    ready = MagicMock(data={"file": {"id": "F1", "mimetype": "image/png", "filetype": "png"}})
    client.files_info = AsyncMock(side_effect=[pending, ready])

    await wait_for_slack_file_ready(client, "F1", timeout_seconds=2.0, poll_interval_seconds=0.01)

    assert client.files_info.await_count == 2


@pytest.mark.asyncio
async def test_wait_for_slack_file_ready_exits_on_missing_scope():
    client = MagicMock()
    client.files_info = AsyncMock(
        side_effect=SlackApiError("missing scope", {"error": "missing_scope", "needed": "files:read"})
    )

    await wait_for_slack_file_ready(client, "F1", timeout_seconds=1.0, poll_interval_seconds=0.01)

    assert client.files_info.await_count == 1
