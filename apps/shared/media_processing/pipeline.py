"""Stateless extraction of uploaded bytes. No knowledge-base or indexing calls."""

from __future__ import annotations

import asyncio

import httpx

from apps.config import EnvConfig
from apps.shared.media_processing.domain import (
    PROCESSING_MODE_AUDIO,
    PROCESSING_MODE_DESCRIBE,
    PROCESSING_MODE_DOCUMENT,
    PROCESSING_MODE_OCR,
    MediaProcessingError,
    ProcessingMode,
)
from apps.shared.media_processing.dtos import ProcessedMediaArtifact
from apps.shared.media_processing.html_extraction import normalize_html_for_extraction
from apps.shared.media_processing.pipeline_ports import DocumentParser, ImageProcessor, SpeechToTextPort
from apps.shared.media_processing.validation import TEXT_MIME_TYPES

_HTML_MIMES = frozenset({"text/html", "application/xhtml+xml"})

MAX_CACHED_CHARS = 250_000
ADAPTER_TIMEOUT_SECONDS = 120


class ProcessingPipeline:
    """Dispatch a single request to a configured or injected media adapter."""

    def __init__(
        self,
        *,
        document_parser: DocumentParser | None = None,
        image_processor: ImageProcessor | None = None,
        transcriber: SpeechToTextPort | None = None,
    ) -> None:
        self._document_parser = document_parser or _parse_with_docling
        self._image_processor = image_processor
        self._transcriber = transcriber

    async def process(
        self, *, data: bytes, filename: str, mime_type: str, mode: ProcessingMode
    ) -> ProcessedMediaArtifact:
        try:
            async with asyncio.timeout(ADAPTER_TIMEOUT_SECONDS):
                if mode == PROCESSING_MODE_AUDIO:
                    if self._transcriber is None:
                        raise MediaProcessingError("Audio transcription requires a tenant STT profile")
                    transcript, duration_sec = await self._transcriber(data, filename, mime_type)
                    return self._to_artifact(
                        mode=mode,
                        filename=filename,
                        mime_type=mime_type,
                        field="transcript",
                        value=transcript,
                        duration_sec=duration_sec,
                    )
                if mode == PROCESSING_MODE_DESCRIBE:
                    if self._image_processor is None:
                        raise MediaProcessingError("Image processing requires a tenant vision profile")
                    return self._to_artifact(
                        mode=mode,
                        filename=filename,
                        mime_type=mime_type,
                        field="description",
                        value=await self._image_processor(data, mime_type),
                    )
                if mode == PROCESSING_MODE_OCR:
                    return self._to_artifact(
                        mode=mode,
                        filename=filename,
                        mime_type=mime_type,
                        field="description",
                        value=await self._document_parser(data, filename, mime_type, True),
                    )
                if mode == PROCESSING_MODE_DOCUMENT:
                    return self._to_artifact(
                        mode=mode,
                        filename=filename,
                        mime_type=mime_type,
                        field="text",
                        value=await self._extract_document_text(data, filename, mime_type),
                    )
                raise MediaProcessingError("Processing mode does not match the attachment type")
        except MediaProcessingError:
            raise
        except Exception as exc:
            raise MediaProcessingError("Attachment extraction failed; it can be retried") from exc

    async def _extract_document_text(self, data: bytes, filename: str, mime_type: str) -> str:
        if mime_type in TEXT_MIME_TYPES:
            text = data.decode("utf-8-sig")
            lower_name = filename.lower()
            if mime_type in _HTML_MIMES or lower_name.endswith((".html", ".htm")):
                return normalize_html_for_extraction(text)
            return text
        return await self._document_parser(data, filename, mime_type, EnvConfig.DOCLING_DO_OCR)

    @staticmethod
    def _to_artifact(
        *,
        mode: ProcessingMode,
        filename: str,
        mime_type: str,
        field: str,
        value: str,
        duration_sec: float | None = None,
    ) -> ProcessedMediaArtifact:
        if not isinstance(value, str):
            raise MediaProcessingError("Attachment extractor returned an invalid result")
        if mode != PROCESSING_MODE_DOCUMENT and not value.strip():
            raise MediaProcessingError("The extractor returned no text for this attachment.")
        return ProcessedMediaArtifact(
            mode=mode,
            filename=filename,
            mime_type=mime_type,
            duration_sec=duration_sec,
            truncated=len(value) > MAX_CACHED_CHARS,
            **{field: value[:MAX_CACHED_CHARS]},
        )


async def _parse_with_docling(data: bytes, filename: str, mime_type: str, do_ocr: bool) -> str:
    base_url = EnvConfig.DOCLING_SERVICE_URL.rstrip("/")
    if not base_url:
        raise MediaProcessingError("Document and OCR parsing are not configured")
    headers = {"Accept": "application/json"}
    if EnvConfig.DOCLING_API_KEY:
        headers["X-Api-Key"] = EnvConfig.DOCLING_API_KEY
    async with httpx.AsyncClient(timeout=EnvConfig.DOCLING_TASK_TIMEOUT_SECONDS) as client:
        response = await client.post(
            f"{base_url}/v1/convert/file",
            headers=headers,
            files={"files": (filename, data, mime_type)},
            data={
                "to_formats": "md",
                "do_ocr": str(do_ocr).lower(),
                "include_images": "false",
                "abort_on_error": "true",
            },
        )
        response.raise_for_status()
        payload = response.json()
    document = payload.get("document")
    if payload.get("status", "success") not in {"success", "partial_success"} or not isinstance(document, dict):
        raise MediaProcessingError("Document extractor could not parse the attachment")
    markdown = document.get("md_content")
    if not isinstance(markdown, str):
        raise MediaProcessingError("Document extractor returned an invalid result")
    return markdown
