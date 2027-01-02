"""Unit tests for the SenseVoice sidecar HTTP guards."""

from __future__ import annotations

import asyncio
import importlib.util
import io
import threading
from pathlib import Path

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from httpx import ASGITransport, AsyncClient

SERVER_PATH = Path(__file__).resolve().parents[3] / "deploy/docker/sensevoice/server.py"


def _load_server():
    spec = importlib.util.spec_from_file_location("sensevoice_server", SERVER_PATH)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def sensevoice(monkeypatch):
    server = _load_server()
    server._model = object()
    monkeypatch.setattr(server, "_transcribe_file", lambda _path: "synthetic transcript")
    monkeypatch.setattr(server, "_probe_duration_seconds", lambda _path: 1.25)
    monkeypatch.delenv("SENSEVOICE_API_KEY", raising=False)
    monkeypatch.setenv("SENSEVOICE_MAX_DURATION_SECONDS", "300")
    monkeypatch.setenv("SENSEVOICE_MAX_QUEUE", "1")
    server.reset_inference_gate()
    return server


def _audio_file(name: str = "clip.wav", content: bytes = b"synthetic-audio") -> dict:
    return {"file": (name, io.BytesIO(content), "audio/wav")}


def test_health_does_not_require_api_key(sensevoice, monkeypatch):
    monkeypatch.setenv("SENSEVOICE_API_KEY", "test-sensevoice-key")
    client = TestClient(sensevoice.app)
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"


def test_transcription_requires_matching_bearer_token(sensevoice, monkeypatch):
    monkeypatch.setenv("SENSEVOICE_API_KEY", "test-sensevoice-key")
    client = TestClient(sensevoice.app)

    missing = client.post("/v1/audio/transcriptions", files=_audio_file(), data={"model": "sensevoice"})
    wrong = client.post(
        "/v1/audio/transcriptions",
        files=_audio_file(),
        data={"model": "sensevoice"},
        headers={"Authorization": "Bearer other-key"},
    )
    ok = client.post(
        "/v1/audio/transcriptions",
        files=_audio_file(),
        data={"model": "sensevoice"},
        headers={"Authorization": "Bearer test-sensevoice-key"},
    )

    assert missing.status_code == 401
    assert wrong.status_code == 401
    assert ok.status_code == 200
    assert ok.json() == {"text": "synthetic transcript", "duration": 1.25}


def test_transcription_rejects_oversized_upload(sensevoice, monkeypatch):
    monkeypatch.setattr(sensevoice, "MAX_UPLOAD_BYTES", 8)
    client = TestClient(sensevoice.app)
    response = client.post(
        "/v1/audio/transcriptions",
        files=_audio_file(content=b"0123456789"),
        data={"model": "sensevoice"},
    )
    assert response.status_code == 413


def test_transcription_rejects_audio_over_duration_limit(sensevoice, monkeypatch):
    monkeypatch.setattr(sensevoice, "_probe_duration_seconds", lambda _path: 301.0)
    client = TestClient(sensevoice.app)
    response = client.post(
        "/v1/audio/transcriptions",
        files=_audio_file(),
        data={"model": "sensevoice"},
    )
    assert response.status_code == 413


@pytest.mark.asyncio
async def test_transcription_returns_503_when_queue_is_full(sensevoice, monkeypatch):
    started = threading.Event()
    release = threading.Event()

    def _blocked_transcribe(_path: str) -> str:
        started.set()
        release.wait(timeout=5)
        return "synthetic transcript"

    monkeypatch.setattr(sensevoice, "_transcribe_file", _blocked_transcribe)
    transport = ASGITransport(app=sensevoice.app)
    async with AsyncClient(transport=transport, base_url="http://sensevoice.test") as client:
        first = asyncio.create_task(
            client.post("/v1/audio/transcriptions", files=_audio_file(), data={"model": "sensevoice"})
        )
        assert await asyncio.to_thread(started.wait, 2)
        second = asyncio.create_task(
            client.post("/v1/audio/transcriptions", files=_audio_file(), data={"model": "sensevoice"})
        )
        for _ in range(50):
            if sensevoice._gate is not None and sensevoice._gate._waiting >= 1:
                break
            await asyncio.sleep(0.02)
        else:
            raise AssertionError("second request did not enter the wait queue")
        third = await client.post(
            "/v1/audio/transcriptions",
            files=_audio_file(),
            data={"model": "sensevoice"},
        )
        release.set()
        first_response = await first
        second_response = await second
        recovered = await client.post(
            "/v1/audio/transcriptions",
            files=_audio_file(),
            data={"model": "sensevoice"},
        )

    assert third.status_code == 503
    assert first_response.status_code == 200
    assert second_response.status_code == 200
    assert recovered.status_code == 200


async def _wait_for_waiting(server, expected: int) -> None:
    for _ in range(50):
        if server._gate is not None and server._gate._waiting >= expected:
            return
        await asyncio.sleep(0.02)
    raise AssertionError(f"queue waiters did not reach {expected}")


@pytest.mark.asyncio
async def test_queue_keeps_transcription_single_flight(sensevoice, monkeypatch):
    started = threading.Event()
    release = threading.Event()
    in_flight = 0
    max_in_flight = 0
    started_count = 0
    lock = threading.Lock()

    def _blocked_transcribe(_path: str) -> str:
        nonlocal in_flight, max_in_flight, started_count
        with lock:
            in_flight += 1
            started_count += 1
            max_in_flight = max(max_in_flight, in_flight)
        started.set()
        release.wait(timeout=5)
        with lock:
            in_flight -= 1
        return "synthetic transcript"

    monkeypatch.setattr(sensevoice, "_transcribe_file", _blocked_transcribe)
    transport = ASGITransport(app=sensevoice.app)
    async with AsyncClient(transport=transport, base_url="http://sensevoice.test") as client:
        first = asyncio.create_task(
            client.post("/v1/audio/transcriptions", files=_audio_file(), data={"model": "sensevoice"})
        )
        assert await asyncio.to_thread(started.wait, 2)
        second = asyncio.create_task(
            client.post("/v1/audio/transcriptions", files=_audio_file(), data={"model": "sensevoice"})
        )
        await _wait_for_waiting(sensevoice, 1)
        assert started_count == 1
        release.set()
        first_response = await first
        second_response = await second

    assert first_response.status_code == 200
    assert second_response.status_code == 200
    assert started_count == 2
    assert max_in_flight == 1


@pytest.mark.asyncio
async def test_transcription_failure_releases_the_gate(sensevoice, monkeypatch):
    calls = {"count": 0}

    def _fail_once(_path: str) -> str:
        calls["count"] += 1
        if calls["count"] == 1:
            raise RuntimeError("synthetic transcription failure")
        return "synthetic transcript"

    monkeypatch.setattr(sensevoice, "_transcribe_file", _fail_once)
    transport = ASGITransport(app=sensevoice.app)
    async with AsyncClient(transport=transport, base_url="http://sensevoice.test") as client:
        failed = await client.post(
            "/v1/audio/transcriptions",
            files=_audio_file(),
            data={"model": "sensevoice"},
        )
        recovered = await client.post(
            "/v1/audio/transcriptions",
            files=_audio_file(),
            data={"model": "sensevoice"},
        )

    assert failed.status_code == 500
    assert recovered.status_code == 200
    assert recovered.json()["text"] == "synthetic transcript"


@pytest.mark.asyncio
async def test_zero_queue_rejects_a_second_in_flight_request(sensevoice, monkeypatch):
    monkeypatch.setenv("SENSEVOICE_MAX_QUEUE", "0")
    sensevoice.reset_inference_gate()
    started = threading.Event()
    release = threading.Event()

    def _blocked_transcribe(_path: str) -> str:
        started.set()
        release.wait(timeout=5)
        return "synthetic transcript"

    monkeypatch.setattr(sensevoice, "_transcribe_file", _blocked_transcribe)
    transport = ASGITransport(app=sensevoice.app)
    async with AsyncClient(transport=transport, base_url="http://sensevoice.test") as client:
        first = asyncio.create_task(
            client.post("/v1/audio/transcriptions", files=_audio_file(), data={"model": "sensevoice"})
        )
        assert await asyncio.to_thread(started.wait, 2)
        second = await client.post(
            "/v1/audio/transcriptions",
            files=_audio_file(),
            data={"model": "sensevoice"},
        )
        release.set()
        first_response = await first

    assert second.status_code == 503
    assert first_response.status_code == 200


@pytest.mark.asyncio
async def test_gate_rejects_when_runner_and_waiters_are_full(sensevoice):
    gate = sensevoice._InferenceGate(1)
    await gate.acquire()
    waiter = asyncio.create_task(gate.acquire())
    await _wait_for_waiting_gate(gate, 1)

    with pytest.raises(HTTPException) as error:
        await gate.acquire()
    assert error.value.status_code == 503

    await gate.release()
    await waiter
    await gate.release()
    assert gate._running == 0
    assert gate._waiting == 0


async def _wait_for_waiting_gate(gate, expected: int) -> None:
    for _ in range(50):
        if gate._waiting >= expected:
            return
        await asyncio.sleep(0.02)
    raise AssertionError(f"gate waiters did not reach {expected}")
