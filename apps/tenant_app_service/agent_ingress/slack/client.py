"""Slack Web API client adapter.

The only place that calls Slack HTTP. Defines SlackClientPort protocol so
unit/integration tests can mock the HTTP boundary, not domain logic.
"""

from __future__ import annotations

import asyncio
import time
from typing import Any, Protocol

from slack_sdk.errors import SlackApiError
from slack_sdk.web.async_client import AsyncWebClient

from apps.shared.infra.logging import get_logger

logger = get_logger(__name__)


def _slack_response_dict(exc: SlackApiError) -> dict[str, Any]:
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


class SlackClientPort(Protocol):
    """Port for Slack Web API calls. Implementations must be async."""

    async def auth_test(self, *, bot_token: str) -> dict[str, Any]:
        """Validate the bot token and return team info."""
        ...

    async def users_info(self, *, bot_token: str, user_id: str) -> dict[str, Any] | None:
        """Fetch a Slack user's profile (email, display_name)."""
        ...

    async def chat_post_message(
        self,
        *,
        bot_token: str,
        channel: str,
        text: str,
        thread_ts: str | None = None,
        blocks: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        """Post a message to a channel, optionally threaded."""
        ...

    async def chat_post_ephemeral(
        self,
        *,
        bot_token: str,
        channel: str,
        user: str,
        text: str,
        thread_ts: str | None = None,
    ) -> dict[str, Any]:
        """Post a message visible only to one user in a channel or thread."""
        ...

    async def chat_update(
        self,
        *,
        bot_token: str,
        channel: str,
        ts: str,
        text: str,
        blocks: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        """Update a previously posted message (thinking -> final reply)."""
        ...

    async def views_open(self, *, bot_token: str, trigger_id: str, view: dict[str, Any]) -> dict[str, Any]:
        """Open a modal view."""
        ...

    async def conversations_open(self, *, bot_token: str, users: str) -> dict[str, Any]:
        """Open a DM channel with one or more users."""
        ...

    async def upload_file(self, *, bot_token: str, filename: str, content: bytes) -> str:
        """Upload image bytes and return the Slack file id for Block Kit ``slack_file`` blocks.

        Do not pass ``channel`` here — sharing the file into the channel creates a second
        message; the image block on ``chat.postMessage`` / ``chat.update`` references the id.
        """
        ...

    async def create_canvas(self, *, bot_token: str, title: str, markdown: str) -> str:
        """Create a Slack Canvas from GFM Markdown and return its id."""
        ...

    async def grant_canvas_read(
        self,
        *,
        bot_token: str,
        canvas_id: str,
        channel_id: str | None = None,
        user_id: str | None = None,
    ) -> None:
        """Grant read access to a Canvas for one channel or one user."""
        ...

    async def canvas_permalink(self, *, bot_token: str, canvas_id: str) -> str:
        """Return the permalink for a Canvas file."""
        ...

    async def file_permalink(self, *, bot_token: str, file_id: str) -> str | None:
        """Return a Slack file permalink suitable for Canvas markdown."""
        ...

    async def get_canvas_markdown(
        self,
        *,
        bot_token: str,
        canvas_id: str,
        bot_user_id: str | None = None,
    ) -> str | None:
        """Return canvas body as markdown via ``canvases.getContent`` (requires ``canvases:read``)."""
        ...


class SlackWebClient:
    """Production Slack Web API adapter backed by slack-sdk AsyncWebClient."""

    async def auth_test(self, *, bot_token: str) -> dict[str, Any]:
        client = AsyncWebClient(token=bot_token)
        try:
            resp = await client.auth_test()
            return dict(resp.data or {})
        except SlackApiError as exc:
            logger.warning("Slack auth.test failed: %s", exc)
            return {"ok": False, "error": str(exc.response.get("error") if exc.response else exc)}

    async def users_info(self, *, bot_token: str, user_id: str) -> dict[str, Any] | None:
        client = AsyncWebClient(token=bot_token)
        try:
            resp = await client.users_info(user=user_id)
            user = resp.data.get("user") if resp.data else None
            return dict(user) if user else None
        except SlackApiError as exc:
            logger.warning("Slack users.info failed for %s: %s", user_id, exc)
            return None

    async def chat_post_message(
        self,
        *,
        bot_token: str,
        channel: str,
        text: str,
        thread_ts: str | None = None,
        blocks: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        client = AsyncWebClient(token=bot_token)
        kwargs: dict[str, Any] = {"channel": channel, "text": text}
        if thread_ts:
            kwargs["thread_ts"] = thread_ts
        if blocks:
            kwargs["blocks"] = blocks
        resp = await client.chat_postMessage(**kwargs)
        return dict(resp.data or {})

    async def chat_post_ephemeral(
        self,
        *,
        bot_token: str,
        channel: str,
        user: str,
        text: str,
        thread_ts: str | None = None,
    ) -> dict[str, Any]:
        client = AsyncWebClient(token=bot_token)
        kwargs: dict[str, Any] = {"channel": channel, "user": user, "text": text}
        if thread_ts:
            kwargs["thread_ts"] = thread_ts
        resp = await client.chat_postEphemeral(**kwargs)
        return dict(resp.data or {})

    async def chat_update(
        self,
        *,
        bot_token: str,
        channel: str,
        ts: str,
        text: str,
        blocks: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        client = AsyncWebClient(token=bot_token)
        kwargs: dict[str, Any] = {"channel": channel, "ts": ts, "text": text}
        if blocks:
            kwargs["blocks"] = blocks
        resp = await client.chat_update(**kwargs)
        return dict(resp.data or {})

    async def views_open(self, *, bot_token: str, trigger_id: str, view: dict[str, Any]) -> dict[str, Any]:
        client = AsyncWebClient(token=bot_token)
        resp = await client.views_open(trigger_id=trigger_id, view=view)
        return dict(resp.data or {})

    async def conversations_open(self, *, bot_token: str, users: str) -> dict[str, Any]:
        client = AsyncWebClient(token=bot_token)
        resp = await client.conversations_open(users=users)
        return dict(resp.data or {})

    async def upload_file(self, *, bot_token: str, filename: str, content: bytes) -> str:
        client = AsyncWebClient(token=bot_token)
        resp = await client.files_upload_v2(
            filename=filename,
            content=content,
            request_file_info=True,
        )
        file_id = _file_id(dict(resp.data or {}))
        await wait_for_slack_file_ready(client, file_id)
        return file_id

    async def create_canvas(self, *, bot_token: str, title: str, markdown: str) -> str:
        client = AsyncWebClient(token=bot_token)
        resp = await client.canvases_create(
            title=title,
            document_content={"type": "markdown", "markdown": markdown},
        )
        data = dict(resp.data or {})
        canvas_id = data.get("canvas_id")
        if not canvas_id:
            raise SlackApiError("canvas_id missing", data)
        return str(canvas_id)

    async def grant_canvas_read(
        self,
        *,
        bot_token: str,
        canvas_id: str,
        channel_id: str | None = None,
        user_id: str | None = None,
    ) -> None:
        client = AsyncWebClient(token=bot_token)
        try:
            if user_id:
                await client.canvases_access_set(
                    canvas_id=canvas_id,
                    access_level="read",
                    user_ids=[user_id],
                )
                return
            if not channel_id:
                raise SlackApiError("canvas access target missing", {"error": "invalid_arguments"})
            await client.canvases_access_set(
                canvas_id=canvas_id,
                access_level="read",
                channel_ids=[channel_id],
            )
        except SlackApiError as exc:
            payload = _slack_response_dict(exc)
            error = payload.get("error")
            logger.warning(
                "Slack canvases.access.set failed canvas_id=%s error=%s",
                canvas_id,
                error or exc,
            )
            raise

    async def canvas_permalink(self, *, bot_token: str, canvas_id: str) -> str:
        client = AsyncWebClient(token=bot_token)
        resp = await client.files_info(file=canvas_id)
        data = dict(resp.data or {})
        permalink = (data.get("file") or {}).get("permalink")
        if not permalink:
            raise SlackApiError("canvas permalink missing", data)
        return str(permalink)

    async def get_canvas_markdown(
        self,
        *,
        bot_token: str,
        canvas_id: str,
        bot_user_id: str | None = None,
    ) -> str | None:
        client = AsyncWebClient(token=bot_token)
        try:
            resp = await client.canvases_getContent(canvas_id=canvas_id, content_type="markdown")
        except SlackApiError as exc:
            payload = _slack_response_dict(exc)
            error = payload.get("error")
            if error == "canvas_not_found":
                await _log_canvas_not_found_diagnostic(
                    client,
                    canvas_id=canvas_id,
                    bot_user_id=bot_user_id,
                )
            elif error == "missing_scope":
                logger.warning(
                    "Slack canvases.getContent missing_scope canvas_id=%s "
                    "(reinstall the Slack app with canvases:read on the bot)",
                    canvas_id,
                )
            else:
                logger.warning("Slack canvases.getContent failed for %s: %s", canvas_id, exc)
            return None
        data = dict(resp.data or {})
        content = data.get("content")
        if isinstance(content, str) and content.strip():
            return content
        return None

    async def file_permalink(self, *, bot_token: str, file_id: str) -> str | None:
        client = AsyncWebClient(token=bot_token)
        try:
            resp = await client.files_info(file=file_id)
        except SlackApiError as exc:
            payload = _slack_response_dict(exc)
            if payload.get("error") == "missing_scope" and payload.get("needed") == "files:read":
                logger.warning(
                    "Slack bot token is missing files:read (file=%s). "
                    "Add files:read under OAuth scopes and reinstall the app to the workspace.",
                    file_id,
                )
            else:
                logger.warning("Slack files.info failed for %s: %s", file_id, exc)
            return None
        file_obj = dict(resp.data or {}).get("file") or {}
        return file_obj.get("permalink") or file_obj.get("url_private")


async def wait_for_slack_file_ready(
    client: AsyncWebClient,
    file_id: str,
    *,
    timeout_seconds: float = 20.0,
    poll_interval_seconds: float = 0.25,
) -> None:
    """Poll ``files.info`` until Slack finishes processing an upload for Block Kit ``slack_file`` blocks."""
    deadline = time.monotonic() + timeout_seconds
    last_error: SlackApiError | None = None
    while time.monotonic() < deadline:
        try:
            resp = await client.files_info(file=file_id)
        except SlackApiError as exc:
            last_error = exc
            payload = _slack_response_dict(exc)
            if payload.get("error") == "missing_scope":
                logger.warning(
                    "Slack bot token is missing files:read; cannot wait for file %s to be ready. "
                    "Add files:read and reinstall the app, or inline images may fail.",
                    file_id,
                )
                return
            await asyncio.sleep(poll_interval_seconds)
            continue

        file_obj = dict(resp.data or {}).get("file") or {}
        if file_obj.get("mimetype") or file_obj.get("filetype"):
            return
        await asyncio.sleep(poll_interval_seconds)

    if last_error is not None:
        logger.warning(
            "Timed out waiting for Slack file %s to become ready (last error: %s)",
            file_id,
            last_error,
        )
    else:
        logger.warning("Timed out waiting for Slack file %s to become ready", file_id)


async def _log_canvas_not_found_diagnostic(
    client: AsyncWebClient,
    *,
    canvas_id: str,
    bot_user_id: str | None,
) -> None:
    """Clarify canvas_not_found: Slack means invisible to this bot token, not always wrong id."""
    try:
        resp = await client.files_info(file=canvas_id)
        file_obj = dict(resp.data or {}).get("file") or {}
        creator = file_obj.get("canvas_creator_id") or file_obj.get("user")
        same_bot = creator == bot_user_id if creator and bot_user_id else None
        logger.warning(
            "Slack canvases.getContent canvas_not_found canvas_id=%s "
            "files.info_visible=True filetype=%s creator=%s ingress_bot_user=%s same_app_bot=%s "
            "(if same_app_bot is False the canvas was created by another user/app; "
            "if True but still blocked, reinstall Slack app with canvases:read or re-share canvas)",
            canvas_id,
            file_obj.get("filetype"),
            creator,
            bot_user_id,
            same_bot,
        )
    except SlackApiError as exc:
        payload = _slack_response_dict(exc)
        logger.warning(
            "Slack canvases.getContent canvas_not_found canvas_id=%s files.info_visible=False "
            "files_error=%s ingress_bot_user=%s",
            canvas_id,
            payload.get("error"),
            bot_user_id,
        )


def _file_id(data: dict[str, Any]) -> str:
    file_obj = data.get("file") or {}
    file_id = file_obj.get("id")
    if not file_id:
        files = data.get("files") or []
        if files:
            file_id = files[0].get("id")
    if not file_id:
        raise SlackApiError("file id missing", data)
    return str(file_id)
