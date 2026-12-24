"""Injectable adapter types for ``ProcessingPipeline``.

| Port | Callable signature | Production wiring |
|------|-------------------|-------------------|
| ``ImageDescriber`` | ``(bytes, mime_type) -> str`` | Private vision-capable model via ``describe_image`` |
| ``DocumentParser`` | ``(bytes, filename, mime_type, do_ocr) -> str`` | Docling sync ``/v1/convert/file`` (markdown) |
| ``SpeechToTextPort`` | ``(bytes, filename, mime_type) -> (text, duration?)`` | OpenAI-compatible ``/audio/transcriptions`` |
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable

ImageDescriber = Callable[[bytes, str], Awaitable[str]]
DocumentParser = Callable[[bytes, str, str, bool], Awaitable[str]]
SpeechToTextPort = Callable[[bytes, str, str], Awaitable[tuple[str, float | None]]]
