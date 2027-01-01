import io
from unittest.mock import AsyncMock, MagicMock, Mock
from zipfile import ZipFile

import httpx
import pytest

from apps.config import EnvConfig
from apps.shared.common.exceptions import ValidationError
from apps.shared.infra.egress import IpPolicyTier, transport
from apps.shared.infra.llm import transcription
from apps.shared.llm_providers.domain import ResolvedModelConfig
from apps.shared.media_processing.domain import (
    ChatMediaUploadLimits,
    MediaProcessingError,
    ensure_upload_size,
    resolve_processing_mode,
)
from apps.shared.media_processing.pipeline import ProcessingPipeline
from apps.shared.media_processing.validation import max_upload_bytes, validate_upload, validate_vision_image

_JPG = bytes.fromhex("ff d8 ff c0 00 0b 08 00 01 00 01 01 01 11 00 ff d9")
_PNG = bytes.fromhex(
    "89504e470d0a1a0a0000000d4948445200000001000000010802000000907753de"
    "0000000d49444154789c63f893c4c00400051d01615b8e58ef"
    "0000000049454e44ae426082"
)


def test_upload_size_invariant_uses_injected_limits():
    limits = ChatMediaUploadLimits(image_bytes=10, file_bytes=20, audio_bytes=30)
    ensure_upload_size(kind="image", size_bytes=10, limits=limits)
    with pytest.raises(ValidationError):
        ensure_upload_size(kind="image", size_bytes=11, limits=limits)
    with pytest.raises(ValidationError):
        ensure_upload_size(kind="file", size_bytes=0, limits=limits)


def test_vision_image_limit_matches_upload_image_cap(monkeypatch):
    monkeypatch.setattr(EnvConfig, "CHAT_MEDIA_MAX_IMAGE_BYTES", 8)
    validate_vision_image(mime_type="image/png", size_bytes=8)
    with pytest.raises(MediaProcessingError, match="up to .* MiB"):
        validate_vision_image(mime_type="image/png", size_bytes=9)
    with pytest.raises(MediaProcessingError, match="JPEG, PNG or WebP"):
        validate_vision_image(mime_type="image/gif", size_bytes=1)


def test_resolve_processing_mode_defaults_and_rejects_mismatches():
    assert resolve_processing_mode("image", None) == "describe"
    assert resolve_processing_mode("image", "ocr") == "ocr"
    assert resolve_processing_mode("file", None) == "document"
    assert resolve_processing_mode("audio", None) == "audio"
    with pytest.raises(ValidationError):
        resolve_processing_mode("file", "ocr")
    with pytest.raises(ValidationError):
        resolve_processing_mode("video", None)


@pytest.mark.parametrize(
    ("name", "mime", "data"),
    [
        ("bad.svg", "image/svg+xml", b"<svg></svg>"),
        ("bad.exe", None, b"<?php ?>"),
        ("../sample.jpg", None, _JPG),
        ("sample\r\n.jpg", None, _JPG),
        ("spoof.png", "image/png", b"<svg></svg>"),
        ("spoof.jpg", "text/html", _JPG),
        ("bad.jpg", None, b"\xff\xd8\xfftest"),
        ("oversized-dimensions.jpg", None, bytes.fromhex("ff d8 ff c0 00 0b 08 ff ff ff ff 01 01 11 00 ff d9")),
        ("spoof.txt", "text/plain", b"\x7fELF\x00"),
        ("spoof.pdf", "application/pdf", b"%PDF-1.7\n"),
        ("empty.csv", "text/csv", b""),
    ],
)
def test_rejects_bad_names_active_formats_and_mime_mismatch(name, mime, data):
    with pytest.raises(ValidationError):
        validate_upload(name, data, mime)


def test_utf8_text_formats_include_html_and_decode_in_pipeline_mimes():
    html = "<!doctype html><html><body>hi</body></html>"
    name, media_format = validate_upload("page.html", html.encode(), "text/html")
    assert name == "page.html"
    assert media_format.mime_type == "text/html"
    from apps.shared.media_processing.validation import TEXT_MIME_TYPES

    assert "text/html" in TEXT_MIME_TYPES
    assert "text/css" in TEXT_MIME_TYPES


def test_mislabeled_image_extension_is_canonicalized_from_content():
    filename, media_format = validate_upload("photo.jpg", _PNG, "application/octet-stream")
    assert filename == "photo.png"
    assert media_format.extension == ".png"
    assert media_format.mime_type == "image/png"


def test_content_mismatch_includes_actionable_message_and_code():
    with pytest.raises(ValidationError) as exc_info:
        validate_upload("spoof.png", b"<svg></svg>", "image/png")
    err = exc_info.value
    assert err.details.get("code") == "chat_media_content_mismatch"
    assert "spoof.png" in err.message or ".png" in err.message
    assert "svg" in err.message.lower() or err.details.get("detected_format")


def test_unsupported_extension_lists_allowed_types():
    with pytest.raises(ValidationError) as exc_info:
        validate_upload("photo.heic", b"xxxx", "image/heic")
    err = exc_info.value
    assert err.details.get("code") == "chat_media_unsupported_extension"
    assert ".jpg" in err.message
    assert err.details.get("allowed_extensions")


_MP4 = b"\x00\x00\x00\x18ftypisom" + b"\x00" * 16
_WEBM = b"\x1a\x45\xdf\xa3" + b"\x00" * 16
_OGG = b"OggS" + b"\x00" * 16


@pytest.mark.parametrize(
    ("name", "mime", "data"),
    [
        ("audio_message.mp4", "audio/mp4", _MP4),
        ("audio_message.mp4", "video/mp4", _MP4),
        ("audio_message.m4a", "audio/mp4", _MP4),
        ("clip.webm", "audio/webm", _WEBM),
        ("clip.webm", "video/webm", _WEBM),
        ("note.ogg", "audio/ogg", _OGG),
        ("note.oga", "application/ogg", _OGG),
    ],
)
def test_accepts_slack_and_browser_audio_containers(name, mime, data):
    filename, media_format = validate_upload(name, data, mime)
    assert filename == name
    assert media_format.kind == "audio"


def test_rejects_truncated_mp4_audio_container():
    with pytest.raises(ValidationError) as exc_info:
        validate_upload("audio_message.mp4", b"not-an-mp4", "audio/mp4")
    assert exc_info.value.details.get("code") == "chat_media_content_mismatch"


def test_known_extension_canonicalizes_generic_mime_and_respects_kind_limit(monkeypatch):
    monkeypatch.setattr(EnvConfig, "CHAT_MEDIA_MAX_IMAGE_BYTES", len(_JPG))
    original, media_format = validate_upload("Test.JPEG", _JPG, "application/octet-stream")
    assert (original, media_format.kind, media_format.extension, media_format.mime_type) == (
        "Test.JPEG",
        "image",
        ".jpg",
        "image/jpeg",
    )
    assert max_upload_bytes("image") == len(_JPG)
    monkeypatch.setattr(EnvConfig, "CHAT_MEDIA_MAX_IMAGE_BYTES", len(_JPG) + len(b"extra"))
    # Trailing bytes after EOI are allowed for real camera exports.
    trailing, media_format = validate_upload("Test.JPG", _JPG + b"extra", "application/octet-stream")
    assert trailing == "Test.JPG"
    assert media_format.mime_type == "image/jpeg"
    with pytest.raises(ValidationError, match="between"):
        validate_upload("Test.JPG", _JPG + b"extra" * 100, "application/octet-stream")


def _docx(*extra_names):
    data = io.BytesIO()
    with ZipFile(data, "w") as archive:
        for name in ("[Content_Types].xml", "word/document.xml", *extra_names):
            archive.writestr(name, "<test/>")
    return data.getvalue()


def test_office_zip_must_contain_expected_parts_and_no_paths_or_macros():
    assert validate_upload("sample.docx", _docx())[1].kind == "file"
    for data in (_docx("../escaped"), _docx("word/vbaProject.bin"), b"PK\x03\x04invalid archive"):
        with pytest.raises(ValidationError):
            validate_upload("sample.docx", data)
    with pytest.raises(ValidationError):
        validate_upload("sample.xlsx", _docx())


@pytest.mark.asyncio
async def test_plain_text_is_capped_and_does_not_invoke_docling():
    document = AsyncMock()
    pipeline = ProcessingPipeline(document_parser=document)
    artifact = await pipeline.process(
        data=b"\xef\xbb\xbf" + b"x" * 250_001,
        filename="sample.txt",
        mime_type="text/plain",
        mode="document",
    )
    assert artifact.text == "x" * 250_000
    assert artifact.truncated
    document.assert_not_awaited()


@pytest.mark.asyncio
async def test_configured_docling_receives_only_multipart_bytes(monkeypatch):
    monkeypatch.setattr(EnvConfig, "DOCLING_SERVICE_URL", "https://docling.test")

    def request_handler(request):
        assert request.url.host == "docling.test"
        assert request.method == "POST"
        assert request.headers["Content-Type"].startswith("multipart/form-data;")
        assert b"synthetic bytes" in request.content
        assert request.url.path == "/v1/convert/file"
        assert b'name="files"; filename="sample.pdf"' in request.content
        return httpx.Response(200, json={"status": "success", "document": {"md_content": "extracted"}})

    client = httpx.AsyncClient
    monkeypatch.setattr(
        "apps.shared.media_processing.pipeline.httpx.AsyncClient",
        lambda **kw: client(**kw, transport=httpx.MockTransport(request_handler)),
    )
    pipeline = ProcessingPipeline()
    document = await pipeline.process(
        data=b"synthetic bytes", filename="sample.pdf", mime_type="application/pdf", mode="document"
    )
    assert document.text == "extracted"


@pytest.mark.asyncio
@pytest.mark.parametrize("mode", ["audio", "describe"])
async def test_pipeline_never_falls_back_to_document_parser_for_media(mode):
    document = AsyncMock()
    with pytest.raises(MediaProcessingError, match="profile"):
        await ProcessingPipeline(document_parser=document).process(
            data=b"test", filename="sample", mime_type="application/octet-stream", mode=mode
        )
    document.assert_not_awaited()


@pytest.mark.asyncio
async def test_describe_uses_vision_processor_without_a_mode_argument():
    image = AsyncMock(return_value="a blue square")
    document = AsyncMock()
    artifact = await ProcessingPipeline(document_parser=document, image_processor=image).process(
        data=b"png-bytes", filename="sample.png", mime_type="image/png", mode="describe"
    )
    assert artifact.description == "a blue square"
    image.assert_awaited_once_with(b"png-bytes", "image/png")
    document.assert_not_awaited()


@pytest.mark.asyncio
async def test_ocr_uses_docling_with_ocr_enabled():
    document = AsyncMock(return_value="extracted text")
    image = AsyncMock(return_value="vision")
    artifact = await ProcessingPipeline(document_parser=document, image_processor=image).process(
        data=b"png-bytes", filename="sample.png", mime_type="image/png", mode="ocr"
    )
    assert artifact.description == "extracted text"
    document.assert_awaited_once_with(b"png-bytes", "sample.png", "image/png", True)
    image.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize("mode", ["audio", "describe"])
async def test_blank_media_response_is_not_a_cacheable_success(mode):
    pipeline = ProcessingPipeline(
        transcriber=AsyncMock(return_value=("", None)), image_processor=AsyncMock(return_value="  ")
    )
    with pytest.raises(MediaProcessingError, match="no text"):
        await pipeline.process(data=b"test", filename="sample", mime_type="application/octet-stream", mode=mode)


@pytest.mark.asyncio
async def test_blank_ocr_response_is_not_a_cacheable_success():
    pipeline = ProcessingPipeline(document_parser=AsyncMock(return_value="  "))
    with pytest.raises(MediaProcessingError, match="no text"):
        await pipeline.process(data=b"test", filename="sample.png", mime_type="image/png", mode="ocr")


@pytest.fixture
def speech_model():
    return Mock(
        spec=ResolvedModelConfig, api_base="https://speech.test/v1/", api_key="synthetic-token", model_id="test-stt"
    )


@pytest.mark.asyncio
@pytest.mark.parametrize("duration,expected", [(3.25, 3.25), (-1, None), (True, None), (float("inf"), None)])
async def test_transcription_sends_multipart_to_pinned_provider(monkeypatch, speech_model, duration, expected):
    url = "https://speech.test/v1/audio/transcriptions"
    validate = AsyncMock(return_value=Mock(url=url))
    connector = Mock(return_value=AsyncMock())
    client = MagicMock()
    post = MagicMock()
    client.return_value.__aenter__.return_value.request = post
    response = post.return_value.__aenter__.return_value
    response.status = 200
    response.headers = {}
    response.text = AsyncMock(return_value="")
    response.json = AsyncMock(return_value={"text": "spoken", "duration": duration})
    monkeypatch.setattr(transport, "validate_outbound_http_url", validate)
    monkeypatch.setattr(transport, "aiohttp_connector_for_target", connector)
    monkeypatch.setattr(transport.aiohttp, "ClientSession", client)

    result = await transcription.transcribe_audio(speech_model, b"synthetic bytes", "sample.wav", "audio/wav")
    assert result == ("spoken", expected)
    validate.assert_awaited_once_with(url, ip_policy_tier=IpPolicyTier.PUBLIC)
    connector.assert_called_once_with(validate.return_value)
    assert client.call_args.kwargs["connector"] is connector.return_value
    assert post.call_args.kwargs["method"] == "POST"
    assert post.call_args.kwargs["url"] == url
    assert post.call_args.kwargs["allow_redirects"] is False
    assert post.call_args.kwargs["headers"]["Authorization"] == "Bearer synthetic-token"
    body = post.call_args.kwargs["data"]()
    writer = AsyncMock()
    await body.write(writer)
    content = b"".join(call.args[0] for call in writer.write.await_args_list)
    assert b'name="model"' in content and b"test-stt" in content
    assert b'name="file"; filename="sample.wav"' in content
    assert b"audio/wav" in content and b"synthetic bytes" in content
    assert b"synthetic-token" not in content


@pytest.mark.asyncio
async def test_transcription_rejects_private_destination_before_upload(monkeypatch, speech_model):
    client = Mock()
    monkeypatch.setattr(transport.aiohttp, "ClientSession", client)
    speech_model.api_base = "http://127.0.0.1/v1"
    with pytest.raises(ValidationError):
        await transcription.transcribe_audio(speech_model, b"synthetic bytes", "sample.wav", "audio/wav")
    client.assert_not_called()


@pytest.mark.asyncio
@pytest.mark.parametrize("base", ["https://test:token@speech.test/v1", "https://speech.test/v1?key=token"])
async def test_transcription_rejects_url_credentials_before_egress(monkeypatch, speech_model, base):
    request = AsyncMock()
    monkeypatch.setattr(transcription, "outbound_http_request", request)
    speech_model.api_base = base
    with pytest.raises(ValidationError, match="STT API base"):
        await transcription.transcribe_audio(speech_model, b"synthetic bytes", "sample.wav", "audio/wav")
    request.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize("status", [200, 302, 401, 500])
async def test_transcription_errors_do_not_expose_provider_content(monkeypatch, speech_model, status):
    request = AsyncMock(return_value=(status, {}, {"error": "private provider message"}))
    monkeypatch.setattr(transcription, "outbound_http_request", request)
    with pytest.raises(ValidationError) as error:
        await transcription.transcribe_audio(speech_model, b"synthetic bytes", "sample.wav", "audio/wav")
    assert "private provider message" not in str(error.value)
    assert speech_model.api_key not in str(error.value)
