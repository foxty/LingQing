"""Integration: Slack Events API → flattened user message on ChatRequest."""

from __future__ import annotations

import json
import time
from uuid import uuid4

import pytest

from tests.slack.fake_slack import make_slack_signature_headers
from tests.slack.slack_event_factory import make_event_callback_payload, make_message_event


async def _wait_until(assertion_coro, timeout_seconds: float = 8.0) -> None:
    deadline = time.monotonic() + timeout_seconds
    last_error = None
    while time.monotonic() < deadline:
        try:
            await assertion_coro()
            return
        except AssertionError as exc:
            last_error = exc
            import asyncio

            await asyncio.sleep(0.2)

    if last_error is not None:
        raise last_error
    raise AssertionError("Condition was not met before timeout")


@pytest.mark.asyncio
async def test_dm_with_table_blocks_reaches_chat_request(slack_test_setup):
    from tests.slack.chat_turn_mock import default_chat_response, patch_slack_chat_turn

    client = slack_test_setup["client"]
    tenant = slack_test_setup["tenants"]["tenant_a"]
    signing_secret = slack_test_setup["secrets"]["tenant_a"]
    fake = slack_test_setup["fake_slack"]
    slack_user = f"U_blocks_{uuid4().hex[:8]}"
    channel_id = f"D_blocks_{uuid4().hex[:8]}"
    fake.register_user(slack_user, email=tenant["admin"].email)
    fake.posted_messages.clear()

    captured: dict[str, str] = {}

    def on_complete(_tenant_id, chat_request, _user_dto, _prepared, **_kwargs):
        captured["content"] = chat_request.message.content
        return default_chat_response(content="ack")

    patch_slack_chat_turn(on_complete=on_complete)

    table_blocks = [
        {
            "type": "table",
            "rows": [
                [
                    {"type": "raw_text", "text": "SKU"},
                    {"type": "raw_text", "text": "Count"},
                ],
                [
                    {"type": "raw_text", "text": "ALPHA"},
                    {"type": "raw_number", "number": 7},
                ],
            ],
        }
    ]
    event = make_message_event(
        user_id=slack_user,
        channel_id=channel_id,
        text="",
        team_id="T_TENANT_A",
        blocks=table_blocks,
    )
    event_id = f"Ev_{uuid4().hex[:8]}"
    payload = make_event_callback_payload(event=event, event_id=event_id, team_id="T_TENANT_A")
    body = json.dumps(payload)
    headers = make_slack_signature_headers(signing_secret=signing_secret, body=body)
    resp = await client.post(
        f"/ingress/{slack_test_setup['endpoint_keys']['tenant_a']}/events",
        content=body,
        headers=headers,
    )
    assert resp.status_code == 200
    assert resp.json()["status"] == "ok"

    async def _assert_content() -> None:
        assert "content" in captured
        assert "| SKU | Count |" in captured["content"]
        assert "| ALPHA | 7 |" in captured["content"]

    await _wait_until(_assert_content)
    assert fake.posted_messages, "expected thinking or reply after ingress"


@pytest.mark.asyncio
async def test_canvas_share_reaches_chat_request(slack_test_setup):
    """Direct ``handle_message`` avoids background-task session races with the HTTP test client."""
    from tests.slack.chat_turn_mock import default_chat_response, patch_slack_chat_turn

    from apps.tenant_app_service.agent_ingress.slack.domain import parse_message_event
    from apps.tenant_app_service.agent_ingress.slack.ingress_service import SlackIngressService
    from apps.tenant_app_service.agent_ingress.slack.repository import SlackRepository

    tenant = slack_test_setup["tenants"]["tenant_a"]
    session_factory = slack_test_setup["session_factory"]
    fake = slack_test_setup["fake_slack"]
    slack_user = f"U_canvas_{uuid4().hex[:8]}"
    channel_id = f"D_canvas_{uuid4().hex[:8]}"
    canvas_id = f"F{uuid4().hex[:10].upper()}"
    fake.register_user(slack_user, email=tenant["admin"].email)
    fake.canvas_contents[canvas_id] = "# Launch review\n\n- item one\n- item two"

    captured: dict[str, str] = {}

    def on_complete(_tenant_id, chat_request, _user_dto, _prepared, **_kwargs):
        captured["content"] = chat_request.message.content
        return default_chat_response()

    patch_slack_chat_turn(on_complete=on_complete)

    inner_event = make_message_event(
        user_id=slack_user,
        channel_id=channel_id,
        text=f"Shared this canvas: {canvas_id}",
        team_id="T_TENANT_A",
    )
    message_event = parse_message_event(inner_event, event_id=f"Ev_{uuid4().hex[:8]}")
    assert message_event is not None
    assert canvas_id in message_event.canvas_file_ids

    async with session_factory() as session:
        repo = SlackRepository(session)
        endpoint = await repo.get_endpoint_by_key(slack_test_setup["endpoint_keys"]["tenant_a"])
        assert endpoint is not None
        ingress = SlackIngressService(session)
        await ingress.handle_message(message_event, endpoint.id)
        await session.commit()

    assert "item one" in captured["content"]
    assert f"[Canvas {canvas_id}]" in captured["content"]


@pytest.mark.asyncio
async def test_dm_with_forwarded_table_reaches_chat_request(slack_test_setup):
    """User caption + forwarded table in one event (same background-task pattern as block-only DM)."""
    from tests.slack.chat_turn_mock import default_chat_response, patch_slack_chat_turn

    client = slack_test_setup["client"]
    tenant = slack_test_setup["tenants"]["tenant_a"]
    signing_secret = slack_test_setup["secrets"]["tenant_a"]
    fake = slack_test_setup["fake_slack"]
    slack_user = f"U_fwd_{uuid4().hex[:8]}"
    channel_id = f"D_fwd_{uuid4().hex[:8]}"
    fake.register_user(slack_user, email=tenant["admin"].email)
    fake.posted_messages.clear()

    captured: dict[str, str] = {}

    def on_complete(_tenant_id, chat_request, _user_dto, _prepared, **_kwargs):
        captured["content"] = chat_request.message.content
        return default_chat_response()

    patch_slack_chat_turn(on_complete=on_complete)

    attachment = {
        "is_share": True,
        "author_id": f"U_peer_{uuid4().hex[:6]}",
        "author_name": "Peer Example",
        "channel_id": f"C_peer_{uuid4().hex[:6]}",
        "ts": "1700000001.000200",
        "text": "preview only",
        "message_blocks": [
            {
                "message": {
                    "text": "preview only",
                    "blocks": [
                        {
                            "type": "table",
                            "rows": [
                                [
                                    {"type": "raw_text", "text": "X"},
                                    {"type": "raw_text", "text": "Y"},
                                ]
                            ],
                        }
                    ],
                }
            }
        ],
    }
    event = make_message_event(
        user_id=slack_user,
        channel_id=channel_id,
        text="explain forwarded table",
        team_id="T_TENANT_A",
        attachments=[attachment],
    )
    payload = make_event_callback_payload(event=event, event_id=f"Ev_{uuid4().hex[:8]}", team_id="T_TENANT_A")
    body = json.dumps(payload)
    headers = make_slack_signature_headers(signing_secret=signing_secret, body=body)
    resp = await client.post(
        f"/ingress/{slack_test_setup['endpoint_keys']['tenant_a']}/events",
        content=body,
        headers=headers,
    )
    assert resp.status_code == 200
    assert resp.json()["status"] == "ok"

    async def _assert_content() -> None:
        assert "content" in captured
        assert "explain forwarded table" in captured["content"]
        assert "| X | Y |" in captured["content"]
        assert "[Forwarded message]" in captured["content"]

    await _wait_until(_assert_content)
    assert fake.posted_messages, "expected thinking or reply after ingress"
