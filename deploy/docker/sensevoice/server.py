"""CPU SenseVoice HTTP server with an OpenAI-compatible transcription API."""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import logging
import os
import re
import subprocess
import tempfile
from concurrent.futures import ThreadPoolExecutor
from typing import Any

import uvicorn
from fastapi import FastAPI, File, Form, Header, HTTPException, UploadFile
from fastapi.responses import JSONResponse

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
logger = logging.getLogger(__name__)

DEVICE = os.getenv("FUNASR_DEVICE", "cpu")
MODEL_ALIAS = "sensevoice"
MAX_UPLOAD_BYTES = int(os.getenv("SENSEVOICE_MAX_UPLOAD_BYTES", str(25 * 1024 * 1024)))
PORT = int(os.getenv("FUNASR_PORT", "8000"))
DEFAULT_MAX_DURATION_SECONDS = 300.0
DEFAULT_MAX_QUEUE = 4

app = FastAPI(title="SenseVoice STT", version="1.0.0")
_model: Any = None
_inference = ThreadPoolExecutor(max_workers=1, thread_name_prefix="sensevoice")
_TAG_RE = re.compile(r"<\|[^|]*\|>")
_gate: _InferenceGate | None = None


class _InferenceGate:
    """Allow one in-flight transcription and a bounded number of waiters."""

    def __init__(self, max_queue: int) -> None:
        self._max_queue = max(max_queue, 0)
        self._waiting = 0
        self._running = 0
        self._cond = asyncio.Condition()

    async def acquire(self) -> None:
        async with self._cond:
            if self._running + self._waiting >= 1 + self._max_queue:
                raise HTTPException(status_code=503, detail="Transcription queue is full")
            self._waiting += 1
            try:
                while self._running >= 1:
                    await self._cond.wait()
                self._running = 1
            finally:
                self._waiting -= 1

    async def release(self) -> None:
        async with self._cond:
            self._running = 0
            self._cond.notify()


def _max_duration_seconds() -> float:
    raw = os.getenv("SENSEVOICE_MAX_DURATION_SECONDS", str(int(DEFAULT_MAX_DURATION_SECONDS)))
    try:
        value = float(raw)
    except ValueError:
        return DEFAULT_MAX_DURATION_SECONDS
    return value if value > 0 else DEFAULT_MAX_DURATION_SECONDS


def _max_queue() -> int:
    raw = os.getenv("SENSEVOICE_MAX_QUEUE", str(DEFAULT_MAX_QUEUE))
    try:
        value = int(raw)
    except ValueError:
        return DEFAULT_MAX_QUEUE
    return value if value >= 0 else DEFAULT_MAX_QUEUE


def _inference_gate() -> _InferenceGate:
    global _gate
    if _gate is None:
        _gate = _InferenceGate(_max_queue())
    return _gate


def reset_inference_gate() -> None:
    """Rebuild the queue gate from current environment. Used by tests."""
    global _gate
    _gate = _InferenceGate(_max_queue())


def _configured_api_key() -> str:
    return os.getenv("SENSEVOICE_API_KEY", "").strip()


def _tokens_match(provided: str, expected: str) -> bool:
    return hmac.compare_digest(
        hashlib.sha256(provided.encode("utf-8")).digest(),
        hashlib.sha256(expected.encode("utf-8")).digest(),
    )


def _require_api_key(authorization: str | None) -> None:
    expected = _configured_api_key()
    if not expected:
        return
    prefix = "Bearer "
    if authorization is None or not authorization.startswith(prefix):
        raise HTTPException(status_code=401, detail="Invalid API key")
    provided = authorization[len(prefix) :].strip()
    if not provided or not _tokens_match(provided, expected):
        raise HTTPException(status_code=401, detail="Invalid API key")


def load_model() -> Any:
    global _model
    if _model is not None:
        return _model
    from funasr import AutoModel

    logger.info("Loading SenseVoiceSmall on %s", DEVICE)
    _model = AutoModel(
        model="FunAudioLLM/SenseVoiceSmall",
        hub="hf",
        vad_model="fsmn-vad",
        vad_kwargs={"max_single_segment_time": 30000},
        device=DEVICE,
        disable_update=True,
    )
    logger.info("SenseVoiceSmall ready")
    return _model


def _clean_text(text: str) -> str:
    try:
        from funasr.utils.postprocess_utils import rich_transcription_postprocess

        return rich_transcription_postprocess(text).strip()
    except Exception:
        return _TAG_RE.sub("", text).strip()


def _probe_duration_seconds(path: str) -> float:
    try:
        result = subprocess.run(
            [
                "ffprobe",
                "-v",
                "error",
                "-show_entries",
                "format=duration",
                "-of",
                "default=noprint_wrappers=1:nokey=1",
                path,
            ],
            check=False,
            capture_output=True,
            text=True,
            timeout=10,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise HTTPException(status_code=400, detail="Audio duration could not be determined") from exc
    raw = (result.stdout or "").strip()
    try:
        duration = float(raw)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="Audio duration could not be determined") from exc
    if result.returncode != 0 or duration < 0:
        raise HTTPException(status_code=400, detail="Audio duration could not be determined")
    return duration


def _transcribe_file(path: str) -> str:
    result = load_model().generate(
        input=path,
        language="auto",
        use_itn=True,
        batch_size_s=60,
        merge_vad=True,
        merge_length_s=15,
    )
    if not result or not isinstance(result[0], dict):
        return ""
    text = result[0].get("text") or ""
    return _clean_text(text) if isinstance(text, str) else ""


@app.get("/health")
async def health() -> dict[str, Any]:
    if _model is None:
        raise HTTPException(status_code=503, detail="model not loaded")
    return {"status": "ok", "device": DEVICE, "model": MODEL_ALIAS}


@app.get("/v1/models")
async def list_models(authorization: str | None = Header(default=None)) -> dict[str, Any]:
    _require_api_key(authorization)
    return {
        "object": "list",
        "data": [{"id": MODEL_ALIAS, "object": "model", "owned_by": "funasr"}],
    }


@app.post("/v1/audio/transcriptions")
async def transcribe(
    file: UploadFile = File(...),
    model: str = Form(default=MODEL_ALIAS),
    authorization: str | None = Header(default=None),
) -> JSONResponse:
    _require_api_key(authorization)
    requested = model.strip() or MODEL_ALIAS
    if requested not in {MODEL_ALIAS, "SenseVoiceSmall", "whisper-1"}:
        raise HTTPException(status_code=400, detail=f"Unknown model '{requested}'")

    content = await file.read()
    if not content:
        raise HTTPException(status_code=400, detail="Audio file is empty")
    if len(content) > MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=413, detail="Audio file exceeds the 25MB limit")

    suffix = os.path.splitext(file.filename or "")[1] or ".wav"
    with tempfile.NamedTemporaryFile(suffix=suffix, delete=False) as tmp:
        tmp.write(content)
        path = tmp.name
    gate = _inference_gate()
    acquired = False
    try:
        duration = await asyncio.to_thread(_probe_duration_seconds, path)
        if duration > _max_duration_seconds():
            raise HTTPException(status_code=413, detail="Audio duration exceeds the configured limit")
        await gate.acquire()
        acquired = True
        text = await asyncio.get_running_loop().run_in_executor(_inference, _transcribe_file, path)
    except HTTPException:
        raise
    except Exception as exc:
        logger.exception("SenseVoice transcription failed")
        raise HTTPException(status_code=500, detail="Transcription failed") from exc
    finally:
        if acquired:
            await gate.release()
        os.unlink(path)
    return JSONResponse({"text": text, "duration": duration})


def main() -> None:
    load_model()
    uvicorn.run(app, host="0.0.0.0", port=PORT)


if __name__ == "__main__":
    main()
