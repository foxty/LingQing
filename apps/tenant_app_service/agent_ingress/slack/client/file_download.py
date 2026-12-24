"""Metadata lookup and bounded, authenticated Slack-hosted file downloads."""

from __future__ import annotations

import asyncio
import json
import re
from dataclasses import dataclass
from urllib.parse import urlsplit

import aiohttp
from yarl import URL

from apps.shared.common.exceptions import ValidationError
from apps.shared.infra.egress.http_client import aiohttp_connector_for_target
from apps.shared.infra.egress.profile import OutboundHttpProfile
from apps.shared.infra.egress.ssrf_policy import validate_outbound_http_url
from apps.tenant_app_service.agent_ingress.slack.slack_inbound_canvas import slack_file_is_canvas
from apps.tenant_app_service.agent_ingress.slack.slack_inbound_media import is_slack_file_id

_FILES_INFO_URL = "https://slack.com/api/files.info"
_FILE_HOST = "files.slack.com"
_MAX_INFO_BYTES = 256 * 1024
_DOWNLOAD_TIMEOUT_SECONDS = 15
_FILE_ROUTE = re.compile(r"/files-pri/[A-Z0-9]+-(F[A-Z0-9]+)/.+")
_EGRESS_PROFILE = OutboundHttpProfile()


class SlackFileDownloadError(Exception):
    """Expected lookup, access, or download failure. Messages contain no Slack URLs or credentials."""


@dataclass(frozen=True)
class SlackDownloadedFile:
    filename: str
    mime_type: str | None
    data: bytes


async def download_slack_file(
    *,
    bot_token: str,
    file_id: str,
    channel_id: str,
    max_bytes: int,
) -> SlackDownloadedFile:
    """Look up the registered file; only fetch a Slack-hosted copy shared into this conversation."""
    if not is_slack_file_id(file_id) or not bot_token or not channel_id or max_bytes <= 0:
        raise SlackFileDownloadError("Invalid Slack file request")
    try:
        async with asyncio.timeout(_DOWNLOAD_TIMEOUT_SECONDS):
            info, _ = await _bounded_get(
                _FILES_INFO_URL,
                bot_token=bot_token,
                max_bytes=_MAX_INFO_BYTES,
                query={"file": file_id, "limit": "1"},
            )
            envelope = json.loads(info)
            file = envelope.get("file") if isinstance(envelope, dict) and envelope.get("ok") is True else None
            if not isinstance(file, dict) or file.get("id") != file_id:
                raise SlackFileDownloadError("Slack file metadata unavailable")
            if (
                file.get("is_external") is True
                or file.get("mode") == "external"
                or slack_file_is_canvas(file)
                or not _is_shared_in(file, channel_id)
            ):
                raise SlackFileDownloadError("Slack file is not hosted and shared in this conversation")
            url = file.get("url_private_download") or file.get("url_private")
            if not isinstance(url, str) or not _is_slack_download_url(url, file_id):
                raise SlackFileDownloadError("Slack file download host or path is not approved")
            size = file.get("size")
            if type(size) is int and (size <= 0 or size > max_bytes):
                raise SlackFileDownloadError("Slack file size is outside the allowed limit")
            data, response_mime = await _bounded_get(url, bot_token=bot_token, max_bytes=max_bytes)
            if response_mime in {"text/html", "application/xhtml+xml"}:
                raise SlackFileDownloadError("Slack returned HTML instead of a file download")
    except (aiohttp.ClientError, OSError, ValidationError, ValueError) as exc:
        raise SlackFileDownloadError("Slack file request failed") from exc

    return SlackDownloadedFile(
        filename=_nonempty_string(file.get("name")) or _nonempty_string(file.get("title")) or file_id,
        mime_type=_nonempty_string(file.get("mimetype")) or response_mime,
        data=data,
    )


def _is_shared_in(file: dict, channel_id: str) -> bool:
    for field in ("channels", "groups", "ims"):
        channels = file.get(field)
        if isinstance(channels, list) and channel_id in channels:
            return True
    shares = file.get("shares")
    return isinstance(shares, dict) and any(
        isinstance(visibility, dict) and channel_id in visibility for visibility in shares.values()
    )


def _is_slack_download_url(url: str, file_id: str) -> bool:
    if "\\" in url or any(ord(char) <= 32 or ord(char) == 127 for char in url):
        return False
    try:
        target = urlsplit(url)
        route = _FILE_ROUTE.fullmatch(URL(url).raw_path)
        return (
            target.scheme == "https"
            and target.hostname == _FILE_HOST
            and target.port in (None, 443)
            and target.username is None
            and target.password is None
            and not target.fragment
            and route is not None
            and route[1] == file_id
        )
    except ValueError:
        return False


def _nonempty_string(value: object) -> str | None:
    return (value.strip() or None) if isinstance(value, str) else None


async def _bounded_get(
    url: str,
    *,
    bot_token: str,
    max_bytes: int,
    query: dict[str, str] | None = None,
) -> tuple[bytes, str | None]:
    # Shared HTTP egress currently buffers and decodes text. Reuse its DNS policy
    # and pinned connector with a bounded reader for Slack binary responses.
    target = await validate_outbound_http_url(url, ip_policy_tier=_EGRESS_PROFILE.ip_policy_tier)
    async with aiohttp.ClientSession(
        connector=aiohttp_connector_for_target(target),
        trust_env=False,
        auto_decompress=False,
        cookie_jar=aiohttp.DummyCookieJar(),
    ) as session:
        async with session.get(
            target.url,
            params=query,
            headers={"Authorization": f"Bearer {bot_token}", "Accept-Encoding": "identity"},
            allow_redirects=False,
        ) as response:
            if response.status != 200:
                raise SlackFileDownloadError("Slack file request did not return HTTP 200")
            if response.headers.get("Content-Encoding", "identity").lower() != "identity":
                raise SlackFileDownloadError("Slack returned an unsupported content encoding")
            if response.content_length is not None and response.content_length > max_bytes:
                raise SlackFileDownloadError("Slack file response exceeded the size limit")
            data = bytearray()
            async for chunk in response.content.iter_chunked(64 * 1024):
                if len(data) + len(chunk) > max_bytes:
                    raise SlackFileDownloadError("Slack file response exceeded the size limit")
                data.extend(chunk)
            if not data:
                raise SlackFileDownloadError("Slack file response was empty")
            return bytes(data), response.content_type if response.headers.get("Content-Type") else None
