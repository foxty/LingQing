"""Allowlisted chat media formats and checks that do not run a parser."""

from __future__ import annotations

import io
import re
import stat
import unicodedata
import zipfile
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import PurePosixPath
from typing import Literal
from uuid import UUID

from apps.config import EnvConfig
from apps.shared.common.exceptions import ValidationError
from apps.shared.common.http_utils import normalize_media_type
from apps.shared.common.mime import is_generic_upload_mime
from apps.shared.media.object_keys import media_object_key
from apps.shared.media_processing.domain import (
    VISION_IMAGE_MIME_TYPES,
    ChatMediaUploadLimits,
    MediaKind,
    MediaProcessingError,
    coarse_ingress_byte_limit,
    ensure_upload_size,
    upload_byte_limit,
)

_MIB = 1024 * 1024
_THREAD_SEGMENT = re.compile(r"[A-Za-z0-9_-]{1,255}")
_IMAGE_PIXEL_LIMIT = 40_000_000
_JPEG_FRAME_MARKERS = frozenset({0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF})
_MAX_ARCHIVE_MEMBERS = 2048
_MAX_ARCHIVE_EXPANSION = 128 * _MIB


@dataclass(frozen=True)
class MediaFormat:
    kind: MediaKind
    mime_type: str
    extension: str
    aliases: tuple[str, ...] = ()


_JPG = MediaFormat("image", "image/jpeg", ".jpg", ("image/jpg",))
_WAV = MediaFormat("audio", "audio/wav", ".wav", ("audio/x-wav", "audio/wave", "audio/vnd.wave"))
_FORMATS = {
    ".jpg": _JPG,
    ".jpeg": _JPG,
    ".png": MediaFormat("image", "image/png", ".png"),
    ".gif": MediaFormat("image", "image/gif", ".gif"),
    ".webp": MediaFormat("image", "image/webp", ".webp"),
    ".pdf": MediaFormat("file", "application/pdf", ".pdf"),
    ".docx": MediaFormat("file", "application/vnd.openxmlformats-officedocument.wordprocessingml.document", ".docx"),
    ".pptx": MediaFormat("file", "application/vnd.openxmlformats-officedocument.presentationml.presentation", ".pptx"),
    ".xlsx": MediaFormat("file", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", ".xlsx"),
    ".txt": MediaFormat("file", "text/plain", ".txt"),
    ".md": MediaFormat("file", "text/markdown", ".md", ("text/plain", "text/x-markdown")),
    ".markdown": MediaFormat("file", "text/markdown", ".markdown", ("text/plain", "text/x-markdown")),
    ".csv": MediaFormat("file", "text/csv", ".csv", ("text/plain", "application/csv", "application/vnd.ms-excel")),
    ".tsv": MediaFormat("file", "text/tab-separated-values", ".tsv", ("text/plain",)),
    ".json": MediaFormat("file", "application/json", ".json", ("text/plain",)),
    ".html": MediaFormat("file", "text/html", ".html", ("application/xhtml+xml", "text/plain")),
    ".htm": MediaFormat("file", "text/html", ".htm", ("application/xhtml+xml", "text/plain")),
    ".xml": MediaFormat("file", "application/xml", ".xml", ("text/xml", "text/plain")),
    ".yaml": MediaFormat("file", "application/yaml", ".yaml", ("application/x-yaml", "text/yaml", "text/plain")),
    ".yml": MediaFormat("file", "application/yaml", ".yml", ("application/x-yaml", "text/yaml", "text/plain")),
    ".css": MediaFormat("file", "text/css", ".css", ("text/plain",)),
    ".sql": MediaFormat("file", "application/sql", ".sql", ("text/plain", "application/x-sql")),
    ".toml": MediaFormat("file", "application/toml", ".toml", ("text/plain",)),
    ".ini": MediaFormat("file", "text/plain", ".ini"),
    ".cfg": MediaFormat("file", "text/plain", ".cfg"),
    ".conf": MediaFormat("file", "text/plain", ".conf"),
    ".log": MediaFormat("file", "text/plain", ".log"),
    ".rst": MediaFormat("file", "text/plain", ".rst", ("text/x-rst",)),
    ".properties": MediaFormat("file", "text/plain", ".properties"),
    ".wav": _WAV,
    ".mp3": MediaFormat("audio", "audio/mpeg", ".mp3", ("audio/mp3",)),
    ".flac": MediaFormat("audio", "audio/flac", ".flac", ("audio/x-flac",)),
    ".m4a": MediaFormat("audio", "audio/mp4", ".m4a", ("audio/x-m4a", "audio/m4a")),
    ".mp4": MediaFormat("audio", "audio/mp4", ".mp4", ("video/mp4", "audio/x-m4a", "audio/m4a")),
    ".webm": MediaFormat("audio", "audio/webm", ".webm", ("video/webm",)),
    ".ogg": MediaFormat("audio", "audio/ogg", ".ogg", ("application/ogg", "audio/opus")),
    ".oga": MediaFormat("audio", "audio/ogg", ".oga", ("application/ogg", "audio/opus", "audio/ogg")),
}
_OFFICE_PARTS = {".docx": "word/document.xml", ".pptx": "ppt/presentation.xml", ".xlsx": "xl/workbook.xml"}
_BINARY_FILE_EXTENSIONS = frozenset({".pdf", *_OFFICE_PARTS})
_PLAIN_TEXT_SOURCE_EXTENSIONS = (
    ".py",
    ".js",
    ".mjs",
    ".cjs",
    ".ts",
    ".tsx",
    ".jsx",
    ".java",
    ".go",
    ".rs",
    ".rb",
    ".php",
    ".sh",
    ".bash",
    ".zsh",
    ".c",
    ".h",
    ".cpp",
    ".hpp",
    ".cs",
    ".swift",
    ".kt",
    ".kts",
    ".scala",
    ".r",
    ".lua",
    ".pl",
    ".pm",
    ".vb",
    ".ps1",
    ".bat",
    ".cmd",
)
for _plain_ext in _PLAIN_TEXT_SOURCE_EXTENSIONS:
    _FORMATS[_plain_ext] = MediaFormat("file", "text/plain", _plain_ext)
_ALLOWED_EXTENSIONS_TEXT = ", ".join(sorted(_FORMATS))


def upload_accept_attribute(*, kinds: Iterable[MediaKind]) -> str:
    """HTML ``accept`` value for chat media kinds (extensions + MIME types)."""
    kind_set = frozenset(kinds)
    if not kind_set:
        return ""
    tokens: list[str] = []
    seen: set[str] = set()
    for fmt in _FORMATS.values():
        if fmt.kind not in kind_set:
            continue
        for token in (fmt.extension, fmt.mime_type, *fmt.aliases):
            if token not in seen:
                seen.add(token)
                tokens.append(token)
    return ",".join(sorted(tokens, key=lambda value: (not value.startswith("."), value)))


def _utf8_file_mime_types() -> frozenset[str]:
    """MIME types for file kinds decoded as UTF-8 in the processing pipeline (not Docling binaries)."""
    mimes: set[str] = set()
    for fmt in _FORMATS.values():
        if fmt.kind == "file" and fmt.extension not in _BINARY_FILE_EXTENSIONS:
            mimes.add(fmt.mime_type)
            mimes.update(fmt.aliases)
    return frozenset(mimes)


TEXT_MIME_TYPES = _utf8_file_mime_types()


def _upload_validation_error(code: str, message: str, **details: object) -> ValidationError:
    return ValidationError(message, details={"code": code, **details})


def chat_media_upload_limits() -> ChatMediaUploadLimits:
    return ChatMediaUploadLimits(
        image_bytes=EnvConfig.CHAT_MEDIA_MAX_IMAGE_BYTES,
        file_bytes=EnvConfig.CHAT_MEDIA_MAX_FILE_BYTES,
        audio_bytes=EnvConfig.CHAT_MEDIA_MAX_AUDIO_BYTES,
    )


def max_upload_bytes(kind: MediaKind | None = None) -> int:
    """Resolve the kind limit, or the largest allowed multipart file when the kind is still unknown."""
    limits = chat_media_upload_limits()
    return coarse_ingress_byte_limit(limits) if kind is None else upload_byte_limit(kind=kind, limits=limits)


def validate_vision_image(*, mime_type: str, size_bytes: int) -> None:
    limit = chat_media_upload_limits().image_bytes
    if mime_type not in VISION_IMAGE_MIME_TYPES or size_bytes > limit:
        limit_mib = limit / (1024 * 1024)
        raise MediaProcessingError(f"Vision requires a JPEG, PNG or WebP image up to {limit_mib:g} MiB")


def normalize_media_id(media_id: str) -> str:
    try:
        normalized = str(UUID(media_id))
    except (ValueError, AttributeError, TypeError) as exc:
        raise ValidationError("Invalid media ID") from exc
    if normalized != media_id.lower():
        raise ValidationError("Invalid media ID")
    return normalized


def validate_thread_id(thread_id: str) -> None:
    if not _THREAD_SEGMENT.fullmatch(thread_id):
        raise ValidationError("Invalid chat thread ID")


def media_format_for_filename(filename: str) -> MediaFormat | None:
    return _FORMATS.get(PurePosixPath(filename).suffix.lower())


def original_object_key(tenant_id: int, thread_id: str, media_id: str, filename: str) -> str:
    """Derive a key solely from canonical IDs and an allowlisted suffix."""
    validate_thread_id(thread_id)
    media_format = _FORMATS.get(PurePosixPath(filename).suffix.lower())
    if media_format is None:
        raise ValidationError("Unsupported media filename extension")
    relative = f"chat/threads/{thread_id}/{normalize_media_id(media_id)}/original{media_format.extension}"
    return media_object_key(tenant_id=tenant_id, relative_key=relative)


def validate_upload(
    filename: str,
    data: bytes,
    mime_type: str | None = None,
    *,
    upload_limits: ChatMediaUploadLimits | None = None,
) -> tuple[str, MediaFormat]:
    filename = unicodedata.normalize("NFC", filename).strip()
    if (
        not filename
        or len(filename) > 255
        or "/" in filename
        or "\\" in filename
        or any(unicodedata.category(char) in {"Cc", "Cf", "Cs"} for char in filename)
    ):
        raise _upload_validation_error("chat_media_invalid_filename", "Invalid attachment filename.", filename=filename)
    suffix = PurePosixPath(filename).suffix.lower()
    media_format = _FORMATS.get(suffix)
    if media_format is None:
        raise _upload_validation_error(
            "chat_media_unsupported_extension",
            f"File type {suffix or '(none)'} is not supported. Allowed: {_ALLOWED_EXTENSIONS_TEXT}.",
            filename=filename,
            extension=suffix or None,
            allowed_extensions=_ALLOWED_EXTENSIONS_TEXT,
        )
    limits = upload_limits or chat_media_upload_limits()
    size = len(data)
    kind_label = media_format.kind
    try:
        ensure_upload_size(kind=kind_label, size_bytes=size, limits=limits)
    except ValidationError as exc:
        limit = upload_byte_limit(kind=kind_label, limits=limits)
        raise _upload_validation_error(
            "chat_media_file_size",
            exc.message,
            filename=filename,
            extension=suffix,
            kind=kind_label,
            size_bytes=size,
            max_bytes=limit,
        ) from exc
    declared = normalize_media_type(mime_type or "")
    expected_mimes = (media_format.mime_type, *media_format.aliases)
    if not is_generic_upload_mime(mime_type) and declared not in expected_mimes:
        raise _upload_validation_error(
            "chat_media_mime_mismatch",
            (
                f"Content type {declared!r} does not match file {suffix} "
                f"(expected {media_format.mime_type}). Rename the file or pick a matching export format."
            ),
            filename=filename,
            extension=suffix,
            declared_mime=declared or None,
            expected_mime=media_format.mime_type,
            expected_mimes=list(expected_mimes),
        )
    if not _matches_format(data, media_format):
        if media_format.kind == "image":
            detected = _detect_image_format(data)
            if detected is not None:
                filename = _filename_with_extension(filename, detected.extension)
                media_format = detected
                return filename, media_format
        hint = _content_format_hint(data, suffix)
        message = (
            f"File contents do not match {suffix} ({media_format.mime_type}). {hint}"
            if hint
            else (
                f"File contents do not match {suffix} ({media_format.mime_type}). "
                "The file may be corrupted, mislabeled, or exported in an unsupported variant."
            )
        )
        raise _upload_validation_error(
            "chat_media_content_mismatch",
            message,
            filename=filename,
            extension=suffix,
            declared_mime=declared or None,
            expected_mime=media_format.mime_type,
            detected_format=hint,
        )
    return filename, media_format


def _filename_with_extension(filename: str, extension: str) -> str:
    stem = PurePosixPath(filename).stem
    if not stem:
        raise _upload_validation_error("chat_media_invalid_filename", "Invalid attachment filename.", filename=filename)
    return f"{stem}{extension}"


def _detect_image_format(data: bytes) -> MediaFormat | None:
    """Pick the allowlisted image format whose magic-byte rules match the payload."""
    for ext in (".png", ".jpg", ".gif", ".webp"):
        media_format = _FORMATS[ext]
        if _matches_format(data, media_format):
            return media_format
    return None


def _content_format_hint(data: bytes, suffix: str) -> str | None:
    """Short, user-facing explanation when magic-byte validation fails."""
    if len(data) >= 12 and data[4:8] == b"ftyp":
        brand = data[8:12].decode("ascii", errors="ignore").lower()
        if brand.startswith(("heic", "heix", "hevc", "mif1", "msf1")):
            return "This looks like HEIC/HEIF; convert to JPEG or PNG before uploading."
        if brand.startswith("avif"):
            return "AVIF images are not supported; export as JPEG, PNG, or WebP."
        if suffix in {".m4a", ".mp4"}:
            return "This MP4/M4A file is not a readable audio container."
    head = data[:64].lstrip()
    if head.startswith((b"<svg", b"<?xml")):
        return "This looks like SVG/XML, which is not supported for chat attachments."
    if head.startswith((b"<!doctype html", b"<html", b"<HTML")) and suffix not in {".html", ".htm", ".xhtml"}:
        return "This looks like HTML; save with a .html or .htm extension."
    if suffix == ".png" and data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "PNG structure check failed; try re-exporting as PNG or JPEG."
    if suffix in {".jpg", ".jpeg"} and data.startswith(b"\xff\xd8") and b"\xff\xd9" not in data:
        return "JPEG looks truncated; try re-exporting the image."
    if suffix == ".png" and data.startswith(b"\xff\xd8\xff"):
        return "Filename is .png but contents look like JPEG; save as .jpg instead."
    if suffix in {".jpg", ".jpeg"} and data.startswith(b"\x89PNG"):
        return "Filename is .jpg but contents look like PNG; save with the matching extension."
    if suffix == ".webp" and data[:4] == b"RIFF":
        return "WebP structure check failed; try another export or use PNG/JPEG."
    if suffix == ".pdf" and data.startswith(b"%PDF"):
        return "PDF structure check failed; re-save or export the document."
    return None


def _matches_format(data: bytes, media_format: MediaFormat) -> bool:
    ext = media_format.extension
    if ext == ".png":
        return _valid_png(data)
    if ext == ".jpg":
        return _valid_jpeg_header(data)
    if ext == ".gif":
        return (
            len(data) >= 14
            and data.startswith((b"GIF87a", b"GIF89a"))
            and _bounded_pixels(data[6:8], data[8:10], "little")
            and data.endswith(b";")
        )
    if ext == ".webp":
        return _valid_riff(data, b"WEBP") and _valid_webp_header(data)
    if ext == ".wav":
        return _valid_riff(data, b"WAVE")
    if ext == ".pdf":
        return bool(re.match(rb"%PDF-[12]\.\d(?:\r|\n)", data)) and data[-1024:].rstrip().endswith(b"%%EOF")
    if ext in _OFFICE_PARTS:
        return _valid_office_archive(data, required_part=_OFFICE_PARTS[ext])
    if ext == ".mp3":
        if data.startswith(b"ID3") and len(data) >= 10 and all(byte < 128 for byte in data[6:10]):
            tag_length = sum(byte << shift for byte, shift in zip(data[6:10], (21, 14, 7, 0), strict=True))
            offset = 10 + tag_length + (10 if data[3] == 4 and data[5] & 16 else 0)
            data = data[offset : offset + 4]
        return len(data) >= 4 and data[0] == 0xFF and data[1] & 0xE6 == 0xE2 and data[2] >> 4 not in (0, 15)
    if ext == ".flac":
        return data.startswith(b"fLaC") and len(data) >= 42 and data[4] & 0x7F == 0 and data[5:8] == b"\x00\x00\x22"
    if ext in {".m4a", ".mp4"}:
        return _valid_mp4(data)
    if ext == ".webm":
        return data.startswith(b"\x1a\x45\xdf\xa3") and len(data) >= 4
    if ext in {".ogg", ".oga"}:
        return data.startswith(b"OggS") and len(data) >= 4
    return _utf8_text(data)


def _valid_mp4(data: bytes) -> bool:
    """Accept ISO BMFF audio containers, including Slack clips labeled as MP4 or M4A."""
    if len(data) < 12 or data[4:8] != b"ftyp":
        return False
    box_size = int.from_bytes(data[:4], "big")
    return 12 <= box_size <= len(data)


def _valid_png(data: bytes) -> bool:
    if not data.startswith(b"\x89PNG\r\n\x1a\n") or len(data) < 33:
        return False
    if data[12:16] != b"IHDR":
        return False
    if not _bounded_pixels(data[16:20], data[20:24], "big"):
        return False
    return data.find(b"IEND\xaeB`\x82") >= 0


def _bounded_pixels(width_bytes: bytes, height_bytes: bytes, byteorder: Literal["little", "big"]) -> bool:
    return 0 < int.from_bytes(width_bytes, byteorder) * int.from_bytes(height_bytes, byteorder) <= _IMAGE_PIXEL_LIMIT


def _jpeg_sof_dimensions(data: bytes) -> tuple[int, int] | None:
    """Best-effort SOF width/height; None when markers are non-standard but still decodable."""
    offset = 2
    limit = len(data)
    while offset + 4 < limit and data[offset] == 0xFF:
        while offset + 1 < limit and data[offset + 1] == 0xFF:
            offset += 1
        if offset + 1 >= limit:
            return None
        marker = data[offset + 1]
        if marker in {0xD9, 0xDA}:
            return None
        if offset + 4 > limit:
            return None
        length = int.from_bytes(data[offset + 2 : offset + 4], "big")
        if length < 2 or offset + 2 + length > limit:
            return None
        if marker in _JPEG_FRAME_MARKERS and length >= 8:
            height = int.from_bytes(data[offset + 5 : offset + 7], "big")
            width = int.from_bytes(data[offset + 7 : offset + 9], "big")
            return width, height
        offset += 2 + length
    return None


def _valid_jpeg_header(data: bytes) -> bool:
    """Ingress guard: JPEG SOI + EOI, with pixel cap when SOF is readable (not a full decoder)."""
    if len(data) < 4 or not data.startswith(b"\xff\xd8"):
        return False
    if b"\xff\xd9" not in data:
        return False
    dimensions = _jpeg_sof_dimensions(data)
    if dimensions is not None:
        width, height = dimensions
        return 0 < width * height <= _IMAGE_PIXEL_LIMIT
    # Many phone exports include extra APP data or trailing bytes after EOI; still treat as image/jpeg.
    return True


def _valid_riff(data: bytes, tag: bytes) -> bool:
    return (
        len(data) >= 20
        and data[:4] == b"RIFF"
        and data[8:12] == tag
        and int.from_bytes(data[4:8], "little") == len(data) - 8
    )


def _valid_webp_header(data: bytes) -> bool:
    chunk_type = data[12:16]
    if chunk_type == b"VP8X" and len(data) >= 30:
        width = 1 + int.from_bytes(data[24:27], "little")
        height = 1 + int.from_bytes(data[27:30], "little")
    elif chunk_type == b"VP8L" and len(data) >= 25 and data[20] == 0x2F:
        dimensions = int.from_bytes(data[21:25], "little")
        width = 1 + (dimensions & 0x3FFF)
        height = 1 + ((dimensions >> 14) & 0x3FFF)
    elif chunk_type == b"VP8 " and len(data) >= 30 and data[23:26] == b"\x9d\x01\x2a":
        width = int.from_bytes(data[26:28], "little") & 0x3FFF
        height = int.from_bytes(data[28:30], "little") & 0x3FFF
    else:
        return False
    return 0 < width * height <= _IMAGE_PIXEL_LIMIT


def _utf8_text(data: bytes) -> bool:
    try:
        data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return False
    return not re.search(rb"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]", data)


def _valid_office_archive(data: bytes, *, required_part: str) -> bool:
    if not data.startswith(b"PK\x03\x04"):
        return False
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            parts = archive.infolist()
            if len(parts) > _MAX_ARCHIVE_MEMBERS or sum(part.file_size for part in parts) > _MAX_ARCHIVE_EXPANSION:
                return False
            names = set()
            for part in parts:
                name = part.orig_filename
                if (
                    not name
                    or name.startswith("/")
                    or "\\" in name
                    or "\x00" in name
                    or ".." in name.split("/")
                    or name in names
                    or part.flag_bits & 1
                    or stat.S_ISLNK(part.external_attr >> 16)
                    or part.compress_type not in {zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED}
                    or name.lower().endswith("vbaproject.bin")
                ):
                    return False
                names.add(name)
            return {"[Content_Types].xml", required_part} <= names
    except (ValueError, zipfile.BadZipFile):
        return False
