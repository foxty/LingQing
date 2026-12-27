"""Tenant admin can configure both media defaults on one provider through the registry API."""

from unittest.mock import AsyncMock
from uuid import uuid4

import httpx
import pytest
from sqlalchemy import event

from apps.shared.common.exceptions import ValidationError
from apps.shared.infra.egress import OutboundHttpProfile
from apps.shared.infra.llm import vision_probe
from apps.shared.llm_providers.service import LLMProviderConfigService
from apps.tenant_app_service.server import app


@pytest.mark.integration
@pytest.mark.asyncio
async def test_media_profiles_from_catalog_to_tenant_defaults(committed_chat_setup, monkeypatch):
    monkeypatch.setattr("apps.shared.llm_providers.service.probe_vision_input", AsyncMock())
    monkeypatch.setattr("apps.shared.llm_providers.service.transcribe_audio", AsyncMock(return_value=("", 1)))
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url="http://testserver/llm-config/",
        headers=committed_chat_setup["owner_headers"],
    ) as client:
        configured = (await client.get("registry/defaults")).json()
        assert configured["stt_profile_id"] is None and configured["vision_profile_id"] is None
        key = uuid4().hex
        provider = await client.post(
            "registry/providers",
            json={
                "display_name": f"test-{uuid4().hex}",
                "api_base": "https://test.invalid/v1",
                "preset_key": "openai",
                "api_key": key,
            },
        )
        assert provider.status_code == 200 and key not in provider.text
        defaults = {}
        for category in ("vision", "stt"):
            catalog = await client.get("models", params={"category": category, "provider": "openai"})
            assert catalog.status_code == 200
            model = catalog.json()[0]
            assert model["category"] == category
            by_category = await client.get("providers/by-category", params={"category": category})
            assert by_category.status_code == 200
            preset = next(item for item in by_category.json() if item["provider"] == "openai")
            assert model in preset["models"]
            profile = await client.post(
                "registry/profiles",
                json={
                    "provider_id": provider.json()["id"],
                    "name": f"test-{uuid4().hex}",
                    "category": category,
                    "model_id": model["model_id"],
                    "catalog_model_key": model["key"],
                },
            )
            assert profile.status_code == 200
            defaults[f"{category}_profile_id"] = profile.json()["id"]
        saved = await client.put("registry/defaults", json=defaults)
        assert saved.status_code == 200
        assert (await client.get("registry/defaults")).json() == {**configured, **defaults}
        assert (await client.get("registry/profiles", params={"category": "llm"})).json() == []
        cleared = await client.put("registry/defaults", json={"vision_profile_id": None})
        assert cleared.json()["vision_profile_id"] is None
        assert cleared.json()["stt_profile_id"] == defaults["stt_profile_id"]


@pytest.mark.integration
@pytest.mark.asyncio
async def test_custom_vision_save_only_persists_successful_current_probe(committed_chat_setup, monkeypatch):
    sessions = committed_chat_setup["session_local"]
    engine = sessions.kw["bind"].sync_engine
    checked_out = set()
    event.listen(engine, "checkout", lambda conn, *_: checked_out.add(conn))
    event.listen(engine, "checkin", lambda conn, *_: checked_out.discard(conn))
    key = uuid4().hex
    base = "https://vision.example.invalid/v1"
    calls = []
    result = "OK"

    async def transport(**kwargs):
        assert not checked_out, "neither auth nor profile sessions should be held while testing"
        assert kwargs["profile"] == OutboundHttpProfile()
        assert kwargs["method"] == "POST" and kwargs["url"] == f"{base}/chat/completions"
        assert kwargs["headers"]["Authorization"] == f"Bearer {key}"
        body = kwargs["body"]
        calls.append(body["model"])
        text, image = body["messages"][0]["content"]
        assert "blue" not in text["text"].lower()
        assert image["type"] == "image_url" and image["image_url"]["url"].startswith("data:image/png;base64,")
        if result == "rotate":
            # Simulate a simultaneous credentials edit while the original probe is in flight.
            changed = await client.put(f"registry/providers/{provider_id}", json={"api_key": uuid4().hex})
            assert changed.status_code == 200
        return 200, {}, {"choices": [{"message": {"content": "Blue" if result == "rotate" else result}}]}

    monkeypatch.setattr(vision_probe, "outbound_http_request", transport)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url="http://testserver/llm-config/",
        headers=committed_chat_setup["owner_headers"],
    ) as client:
        provider = await client.post(
            "registry/providers",
            json={"display_name": uuid4().hex, "api_base": base, "preset_key": None, "api_key": key},
        )
        provider_id = provider.json()["id"]
        draft = {
            "provider_id": provider_id,
            "name": uuid4().hex,
            "category": "vision",
            "source": "custom",
            "catalog_model_key": None,
            "model_id": "test-vision",
            "params": {"_verified_vision_binding": True, "input_modalities": ["text", "image"]},
            "verified_binding": True,
        }
        failed = await client.post("registry/profiles", json=draft)
        assert failed.status_code == 400 and key not in failed.text
        assert (await client.get("registry/profiles")).json() == []
        result = "Blue."
        created = await client.post("registry/profiles", json=draft)
        assert created.status_code == 200 and key not in created.text
        assert created.json()["params"] == {"input_modalities": ["text", "image"]}
        profile_id = created.json()["id"]
        path = f"registry/profiles/{profile_id}"
        defaults = {"vision_profile_id": profile_id}
        assert (await client.put("registry/defaults", json=defaults)).status_code == 200

        result = "incorrect"
        assert (await client.put(path, json={"model_id": "test-new"})).status_code == 400
        assert (await client.get("registry/profiles")).json() == [created.json()]
        result = "Blue"
        assert (await client.put(path, json={"model_id": "test-new"})).status_code == 200
        async with sessions() as db:
            service = LLMProviderConfigService(committed_chat_setup["tenant_id"], db)
            assert (await service.resolve_default_vision_profile()).model_id == "test-new"

        result = "rotate"
        assert (await client.put(path, json={})).status_code == 400
        assert (await client.put("registry/defaults", json=defaults)).status_code == 400
        async with sessions() as db:
            service = LLMProviderConfigService(committed_chat_setup["tenant_id"], db)
            with pytest.raises(ValidationError, match="Test and save"):
                await service.resolve_default_vision_profile()
        assert calls == ["test-vision", "test-vision", "test-new", "test-new", "test-new"]
