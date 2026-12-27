"""Injectable adapter types for ``ProcessingPipeline``.

| Port | Callable signature | Production wiring |
|------|-------------------|-------------------|
| ``ImageProcessor`` | ``(bytes, mime_type, mode) -> str`` | Private tenant vision model for description or OCR |
| ``DocumentParser`` | ``(bytes, filename, mime_type, do_ocr) -> str`` | Docling sync ``/v1/convert/file`` (markdown) |
| ``SpeechToTextPort`` | ``(bytes, filename, mime_type) -> (text, duration?)`` | OpenAI-compatible ``/audio/transcriptions`` |
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Literal

ImageMode = Literal["describe", "ocr"]
ImageProcessor = Callable[[bytes, str, ImageMode], Awaitable[str]]
DocumentParser = Callable[[bytes, str, str, bool], Awaitable[str]]
SpeechToTextPort = Callable[[bytes, str, str], Awaitable[tuple[str, float | None]]]
