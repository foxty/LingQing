"""Verify Slack file metadata authorization and bounded pinned downloads."""

import json
from unittest.mock import AsyncMock, MagicMock, call

import pytest

from apps.shared.infra.egress.errors import OutboundPolicyError, OutboundPolicyErrorCode
from apps.shared.infra.egress.profile import IpPolicyTier
from apps.tenant_app_service.agent_ingress.slack.client import file_download as download

_PRIVATE = "https://files.slack.com/files-pri/TSYNTH-FSYNTH/download/test.pdf"
_FILE = {"id": "FSYNTH", "name": "test.pdf", "mimetype": "application/pdf", "ims": ["DSYNTH"], "size": 6}
_REQUEST = {"bot_token": "xoxb-test", "file_id": "FSYNTH", "channel_id": "DSYNTH", "max_bytes": 6}


@pytest.mark.asyncio
async def test_resolves_registered_file_and_downloads_only_api_supplied_url(monkeypatch):
    fetch = AsyncMock(
        side_effect=[
            (
                json.dumps({"ok": True, "file": {**_FILE, "url_private_download": _PRIVATE}}).encode(),
                "application/json",
            ),
            (b"%PDF-1", "application/pdf"),
        ]
    )
    monkeypatch.setattr(download, "_bounded_get", fetch)
    result = await download.download_slack_file(**_REQUEST)
    assert result == download.SlackDownloadedFile("test.pdf", "application/pdf", b"%PDF-1")
    assert fetch.await_args_list == [
        call(
            "https://slack.com/api/files.info",
            bot_token="xoxb-test",
            max_bytes=256 * 1024,
            query={"file": "FSYNTH", "limit": "1"},
        ),
        call(_PRIVATE, bot_token="xoxb-test", max_bytes=6),
    ]


@pytest.mark.asyncio
async def test_rewrites_slack_audio_clip_mime_for_chat_ingest(monkeypatch):
    clip = {
        "id": "FSYNTH",
        "name": "audio_message.mp4",
        "mimetype": "video/mp4",
        "subtype": "slack_audio",
        "filetype": "mp4",
        "ims": ["DSYNTH"],
        "size": 8,
        "url_private_download": "https://files.slack.com/files-pri/TSYNTH-FSYNTH/download/audio_message.mp4",
    }
    fetch = AsyncMock(
        side_effect=[
            (json.dumps({"ok": True, "file": clip}).encode(), "application/json"),
            (b"ftypclip", "video/mp4"),
        ]
    )
    monkeypatch.setattr(download, "_bounded_get", fetch)
    result = await download.download_slack_file(
        bot_token="xoxb-test", file_id="FSYNTH", channel_id="DSYNTH", max_bytes=8
    )
    assert result == download.SlackDownloadedFile("audio_message.mp4", "audio/mp4", b"ftypclip")


@pytest.mark.asyncio
async def test_downloads_original_slack_audio_when_metadata_only_lists_thumbnail_url(monkeypatch):
    clip = {
        "id": "FSYNTH",
        "name": "audio_message.m4a",
        "mimetype": "audio/mp4",
        "subtype": "slack_audio",
        "filetype": "m4a",
        "ims": ["DSYNTH"],
        "size": 8,
        "url_private_download": (
            "https://files.slack.com/files-tmb/TSYNTH-FSYNTH-abc123/download/audio_message_audio.mp4"
        ),
    }
    original = "https://files.slack.com/files-pri/TSYNTH-FSYNTH/audio_message.m4a"
    fetch = AsyncMock(
        side_effect=[
            (json.dumps({"ok": True, "file": clip}).encode(), "application/json"),
            (b"ftypclip", "audio/mp4"),
        ]
    )
    monkeypatch.setattr(download, "_bounded_get", fetch)
    result = await download.download_slack_file(
        bot_token="xoxb-test", file_id="FSYNTH", channel_id="DSYNTH", max_bytes=8
    )
    assert result == download.SlackDownloadedFile("audio_message.m4a", "audio/mp4", b"ftypclip")
    assert fetch.await_args_list[1] == call(original, bot_token="xoxb-test", max_bytes=8)


@pytest.mark.asyncio
async def test_falls_back_to_thumbnail_audio_url_when_original_download_fails(monkeypatch):
    thumbnail = "https://files.slack.com/files-tmb/TSYNTH-FSYNTH-abc123/download/audio_message_audio.mp4"
    clip = {
        "id": "FSYNTH",
        "name": "audio_message.m4a",
        "mimetype": "audio/mp4",
        "subtype": "slack_audio",
        "filetype": "m4a",
        "ims": ["DSYNTH"],
        "size": 8,
        "url_private_download": thumbnail,
    }
    fetch = AsyncMock(
        side_effect=[
            (json.dumps({"ok": True, "file": clip}).encode(), "application/json"),
            download.SlackFileDownloadError("Slack file request did not return HTTP 200 (status 404)"),
            (b"ftypclip", "video/mp4"),
        ]
    )
    monkeypatch.setattr(download, "_bounded_get", fetch)
    result = await download.download_slack_file(
        bot_token="xoxb-test", file_id="FSYNTH", channel_id="DSYNTH", max_bytes=8
    )
    assert result.data == b"ftypclip"
    assert fetch.await_args_list[2] == call(thumbnail, bot_token="xoxb-test", max_bytes=8)


@pytest.mark.asyncio
async def test_metadata_unavailable_includes_slack_api_error(monkeypatch):
    fetch = AsyncMock(return_value=(json.dumps({"ok": False, "error": "file_not_found"}).encode(), "application/json"))
    monkeypatch.setattr(download, "_bounded_get", fetch)
    with pytest.raises(download.SlackFileDownloadError, match="file_not_found"):
        await download.download_slack_file(**_REQUEST)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "overrides",
    [
        {"url_private_download": "https://files.slack.com.example.test/files-pri/TSYNTH-FSYNTH/test.pdf"},
        {"url_private_download": "https://files.slack.com@example.test/files-pri/TSYNTH-FSYNTH/test.pdf"},
        {"url_private_download": "https://user@files.slack.com/files-pri/TSYNTH-FSYNTH/test.pdf"},
        {"url_private_download": "https://files.slack.com:8443/files-pri/TSYNTH-FSYNTH/test.pdf"},
        {"url_private_download": "http://files.slack.com/files-pri/TSYNTH-FSYNTH/test.pdf"},
        {"url_private_download": "https://files.slack.com/files-pri/TSYNTH-FOTHER/test.pdf"},
        {"url_private_download": "https://files.slack.com/files-pri/TSYNTH-FSYNTH/../../api/test"},
        {"url_private_download": "https://files.slack.com/files-pri/TSYNTH-FSYNTH/%2E%2E/%2E%2E/api/test"},
        {"url_private_download": "https://files.slack.com/files-tmb/TSYNTH-FOTHER-abc123/download/test.pdf"},
        {"url_private_download": "https://evil.example.test/files-tmb/TSYNTH-FSYNTH-abc123/download/test.pdf"},
        {"id": "FOTHER"},
        {"is_external": True},
        {"mode": "external"},
        {"filetype": "quip"},
        {"ims": ["DOTHER"]},
        {"size": 7},
    ],
)
async def test_rejects_unapproved_metadata_before_downloading(monkeypatch, overrides):
    file = {**_FILE, "url_private_download": _PRIVATE, **overrides}
    fetch = AsyncMock(return_value=(json.dumps({"ok": True, "file": file}).encode(), "application/json"))
    monkeypatch.setattr(download, "_bounded_get", fetch)
    with pytest.raises(download.SlackFileDownloadError):
        await download.download_slack_file(**_REQUEST)
    fetch.assert_awaited_once()


def _mock_pinned_request(monkeypatch, *, status=200, headers=None, length=None, chunks=()):
    target = MagicMock(url=_PRIVATE)
    validate = AsyncMock(return_value=target)
    monkeypatch.setattr(download, "validate_outbound_http_url", validate)
    connector = MagicMock()
    connector_factory = MagicMock(return_value=connector)
    monkeypatch.setattr(download, "aiohttp_connector_for_target", connector_factory)
    session_factory = MagicMock()
    monkeypatch.setattr(download.aiohttp, "ClientSession", session_factory)
    session = MagicMock()
    session_factory.return_value.__aenter__.return_value = session
    get = session.get
    response = MagicMock()
    get.return_value.__aenter__.return_value = response
    response.status = status
    response.headers = headers or {"Content-Type": "application/pdf"}
    response.content_type = "application/pdf"
    response.content_length = length
    response.content.iter_chunked.return_value.__aiter__.return_value = chunks
    return validate, connector, connector_factory, session_factory, get, target


@pytest.mark.asyncio
async def test_download_uses_pinned_public_egress_and_never_follows_redirects(monkeypatch):
    validate, connector, connector_factory, session_factory, get, target = _mock_pinned_request(
        monkeypatch, status=302, headers={"Location": "https://example.test/other"}
    )
    with pytest.raises(download.SlackFileDownloadError, match="HTTP 200"):
        await download._bounded_get(_PRIVATE, bot_token="xoxb-test", max_bytes=6)
    validate.assert_awaited_once_with(_PRIVATE, ip_policy_tier=IpPolicyTier.PUBLIC)
    connector_factory.assert_called_once_with(target)
    assert session_factory.call_args.kwargs["connector"] is connector
    assert session_factory.call_args.kwargs["trust_env"] is False
    get.assert_called_once_with(
        _PRIVATE,
        params=None,
        headers={"Authorization": "Bearer xoxb-test", "Accept-Encoding": "identity"},
        allow_redirects=False,
    )


@pytest.mark.asyncio
async def test_dns_policy_rejection_prevents_sending_auth(monkeypatch):
    validate, _, _, session_factory, _, _ = _mock_pinned_request(monkeypatch)
    validate.side_effect = OutboundPolicyError(OutboundPolicyErrorCode.PRIVATE_NETWORK_BLOCKED)
    with pytest.raises(OutboundPolicyError):
        await download._bounded_get(_PRIVATE, bot_token="xoxb-test", max_bytes=6)
    session_factory.assert_not_called()


@pytest.mark.asyncio
@pytest.mark.parametrize(("length", "chunks"), [(7, []), (None, [b"1234", b"567"])])
async def test_download_enforces_cap_with_and_without_content_length(monkeypatch, length, chunks):
    _mock_pinned_request(monkeypatch, length=length, chunks=chunks)
    with pytest.raises(download.SlackFileDownloadError, match="size limit"):
        await download._bounded_get(_PRIVATE, bot_token="xoxb-test", max_bytes=6)


@pytest.mark.asyncio
async def test_download_preserves_binary_bytes_at_limit(monkeypatch):
    _mock_pinned_request(monkeypatch, length=6, chunks=[b"\x00\xff", b"1234"])
    assert await download._bounded_get(_PRIVATE, bot_token="xoxb-test", max_bytes=6) == (
        b"\x00\xff1234",
        "application/pdf",
    )
