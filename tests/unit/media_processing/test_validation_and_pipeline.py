import io
from unittest.mock import AsyncMock
from zipfile import ZipFile

import httpx
import pytest

from apps.config import EnvConfig
from apps.shared.common.exceptions import ValidationError
from apps.shared.media_processing.domain import ChatMediaUploadLimits, ensure_upload_size, resolve_processing_mode
from apps.shared.media_processing.pipeline import ProcessingPipeline
from apps.shared.media_processing.validation import max_upload_bytes, validate_upload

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
async def test_configured_docling_and_stt_receive_only_multipart_bytes(monkeypatch):
    monkeypatch.setattr(EnvConfig, "DOCLING_SERVICE_URL", "https://docling.test")
    monkeypatch.setattr(EnvConfig, "CHAT_MEDIA_STT_BASE_URL", "https://speech.test/v1", raising=False)
    monkeypatch.setattr(EnvConfig, "CHAT_MEDIA_STT_API_KEY", "synthetic-token", raising=False)
    monkeypatch.setattr(EnvConfig, "CHAT_MEDIA_STT_MODEL", "test-model", raising=False)
    processed = []

    def request_handler(request):
        processed.append(request.url.host)
        assert request.method == "POST"
        assert request.headers["Content-Type"].startswith("multipart/form-data;")
        assert b"synthetic bytes" in request.content
        if request.url.host == "docling.test":
            assert request.url.path == "/v1/convert/file"
            assert b'name="files"; filename="sample.pdf"' in request.content
            return httpx.Response(200, json={"status": "success", "document": {"md_content": "extracted"}})
        assert request.url.path == "/v1/audio/transcriptions"
        assert request.headers["Authorization"] == "Bearer synthetic-token"
        assert b'name="file"; filename="sample.wav"' in request.content
        assert b"test-model" in request.content
        return httpx.Response(200, json={"text": "spoken", "duration": 3.25})

    client = httpx.AsyncClient
    monkeypatch.setattr(
        "apps.shared.media_processing.pipeline.httpx.AsyncClient",
        lambda **kw: client(**kw, transport=httpx.MockTransport(request_handler)),
    )
    pipeline = ProcessingPipeline()
    document = await pipeline.process(
        data=b"synthetic bytes", filename="sample.pdf", mime_type="application/pdf", mode="document"
    )
    audio = await pipeline.process(data=b"synthetic bytes", filename="sample.wav", mime_type="audio/wav", mode="audio")
    assert document.text == "extracted"
    assert (audio.transcript, audio.duration_sec) == ("spoken", 3.25)
    assert processed == ["docling.test", "speech.test"]
