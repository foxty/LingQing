"""CPU SenseVoice HTTP server with an OpenAI-compatible transcription API."""

from __future__ import annotations

import asyncio
import logging
import os
import re
import tempfile
from concurrent.futures import ThreadPoolExecutor
from typing import Any

import uvicorn
from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import JSONResponse

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
logger = logging.getLogger(__name__)

DEVICE = os.getenv("FUNASR_DEVICE", "cpu")
MODEL_ALIAS = "sensevoice"
MAX_UPLOAD_BYTES = int(os.getenv("SENSEVOICE_MAX_UPLOAD_BYTES", str(25 * 1024 * 1024)))
PORT = int(os.getenv("FUNASR_PORT", "8000"))

app = FastAPI(title="SenseVoice STT", version="1.0.0")
_model: Any = None
_inference = ThreadPoolExecutor(max_workers=1, thread_name_prefix="sensevoice")
_TAG_RE = re.compile(r"<\|[^|]*\|>")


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
async def list_models() -> dict[str, Any]:
    return {
        "object": "list",
        "data": [{"id": MODEL_ALIAS, "object": "model", "owned_by": "funasr"}],
    }


@app.post("/v1/audio/transcriptions")
async def transcribe(
    file: UploadFile = File(...),
    model: str = Form(default=MODEL_ALIAS),
) -> JSONResponse:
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
    try:
        text = await asyncio.get_running_loop().run_in_executor(_inference, _transcribe_file, path)
    except Exception as exc:
        logger.exception("SenseVoice transcription failed")
        raise HTTPException(status_code=500, detail="Transcription failed") from exc
    finally:
        os.unlink(path)
    return JSONResponse({"text": text})


def main() -> None:
    load_model()
    uvicorn.run(app, host="0.0.0.0", port=PORT)


if __name__ == "__main__":
    main()
