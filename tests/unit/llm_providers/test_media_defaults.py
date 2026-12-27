"""Registry defaults are independent, tenant-scoped and validated again on use."""

import base64
import struct
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
import pytest_asyncio

from apps.shared.common.exceptions import ResourceNotFoundError, ValidationError
from apps.shared.infra.db.models import Tenant
from apps.shared.infra.llm import vision_probe
from apps.shared.infra.llm.provider_catalog import ProviderCatalog
from apps.shared.llm_providers import service as registry
from apps.shared.llm_providers.catalog_dtos import ModelCategory
from apps.shared.llm_providers.dtos import (
    CreateLLMModelProfileRequest,
    CreateLLMProviderRequest,
    UpdateLLMDefaultsRequest,
    UpdateLLMModelProfileRequest,
    UpdateLLMProviderRequest,
)
from apps.shared.llm_providers.service import LLMProviderConfigService

pytestmark = pytest.mark.asyncio


@pytest_asyncio.fixture
async def media_registry(async_db_session, monkeypatch, tmp_path):
    catalog_file = tmp_path / "providers.yaml"
    catalog_file.write_text(
        """providers:
  - key: test
    name: Test provider
    llm_models:
      - model_id: test-vision
        metadata: {input_modalities: [text, image]}
      - test-text
    stt_models: [test-speech]
"""
    )
    catalog = ProviderCatalog(catalog_file)
    monkeypatch.setattr(registry, "get_provider_catalog", lambda: catalog)
    tenant = Tenant(name=f"test-{uuid4().hex}", config={})
    async_db_session.add(tenant)
    await async_db_session.flush()
    service = LLMProviderConfigService(tenant.id, async_db_session)
    provider = await service.create_provider(
        CreateLLMProviderRequest(
            display_name="Test provider",
            preset_key="test",
            api_base="https://models.example.invalid/v1",
            embedding_api_base="https://vectors.example.invalid/v1",
            api_key=uuid4().hex,
        )
    )

    async def create(category, model_id, **kwargs):
        verified_binding = kwargs.pop("verified_binding", None)
        if category == "vision" and verified_binding is None:
            current = await service._require_provider(provider.id)
            verified_binding = current.vision_binding(model_id)
        return await service.create_profile(
            CreateLLMModelProfileRequest(
                name=uuid4().hex, provider_id=provider.id, category=category, model_id=model_id, **kwargs
            ),
            verified_binding=verified_binding,
        )

    speech = await create("stt", "test-speech", catalog_model_key="test/test-speech")
    vision = await create("vision", "test-vision", catalog_model_key="test/test-vision")
    return service, tenant, create, speech, vision


async def test_media_defaults_are_opt_in_and_independent(media_registry):
    service, tenant, create, speech, vision = media_registry
    chat = await create("llm", "test-vision")
    await service.update_defaults(UpdateLLMDefaultsRequest(agent_profile_id=chat.id))
    for resolve in (service.resolve_default_stt_profile, service.resolve_default_vision_profile):
        with pytest.raises(ValidationError, match="not configured"):
            await resolve()

    await service.update_defaults(UpdateLLMDefaultsRequest(vision_profile_id=vision.id))
    await service.update_defaults(UpdateLLMDefaultsRequest(stt_profile_id=speech.id))
    assert (await service.get_defaults()).vision_profile_id == vision.id
    assert (await service.resolve_for_agent(None)).profile_id == chat.id
    for model, profile in (
        (await service.resolve_default_stt_profile(), speech),
        (await service.resolve_default_vision_profile(), vision),
    ):
        assert model.profile_id == profile.id
        assert model.api_base == "https://models.example.invalid/v1"
        with pytest.raises(ValidationError, match="tenant default"):
            await service.delete_profile(profile.id)
        with pytest.raises(ValidationError, match="category"):
            await service.resolve_for_agent(profile.id)

    await service.update_defaults(UpdateLLMDefaultsRequest(stt_profile_id=None))
    await service.delete_profile(speech.id)
    assert tenant.config["llm_defaults"] == {"agent_profile_id": chat.id, "vision_profile_id": vision.id}


async def test_media_defaults_reject_disabled_and_stale_profiles(media_registry, async_db_session):
    service, tenant, _, speech, vision = media_registry
    with pytest.raises(ValidationError, match="category"):
        await service.update_defaults(UpdateLLMDefaultsRequest(stt_profile_id=vision.id))
    other = Tenant(name=f"test-{uuid4().hex}", config={})
    async_db_session.add(other)
    await async_db_session.flush()
    with pytest.raises(ResourceNotFoundError):
        await LLMProviderConfigService(other.id, async_db_session).update_defaults(
            UpdateLLMDefaultsRequest(stt_profile_id=speech.id)
        )
    tenant.config = {"llm_defaults": {"vision_profile_id": speech.id, "stt_profile_id": 123456}}
    with pytest.raises(ValidationError, match="category"):
        await service.resolve_default_vision_profile()
    with pytest.raises(ResourceNotFoundError):
        await service.resolve_default_stt_profile()
    defaults = UpdateLLMDefaultsRequest(stt_profile_id=speech.id, vision_profile_id=vision.id)
    await service.update_defaults(defaults)
    await service.update_provider(speech.provider_id, UpdateLLMProviderRequest(status="disabled"))
    with pytest.raises(ValidationError, match="disabled"):
        await service.update_defaults(defaults)
    for resolve in (service.resolve_default_stt_profile, service.resolve_default_vision_profile):
        with pytest.raises(ValidationError, match="disabled"):
            await resolve()
    await service.update_defaults(UpdateLLMDefaultsRequest(stt_profile_id=None, vision_profile_id=None))


async def test_vision_requires_matching_image_catalog_entry_even_after_provider_change(media_registry):
    service, _, create, _, vision = media_registry
    with pytest.raises(ValidationError, match="catalog"):
        await create("vision", "test-text", params={"input_modalities": ["text", "image"]})
    with pytest.raises(ValidationError, match="catalog"):
        await service.update_profile(vision.id, UpdateLLMModelProfileRequest(model_id="test-text"))
    with pytest.raises(ValidationError, match="image input"):
        await service.update_profile(vision.id, UpdateLLMModelProfileRequest(params={"input_modalities": ["text"]}))
    await service.update_defaults(UpdateLLMDefaultsRequest(vision_profile_id=vision.id))
    await service.update_provider(vision.provider_id, UpdateLLMProviderRequest(preset_key="unknown"))
    with pytest.raises(ValidationError, match="catalog"):
        await service.resolve_default_vision_profile()


async def test_media_connection_probes_use_the_selected_protocol(media_registry, monkeypatch):
    service, _, create, speech, vision = media_registry
    await create("llm", "test-text")
    transcribe = AsyncMock(return_value=("", 1))
    chat = AsyncMock()
    monkeypatch.setattr(registry, "transcribe_audio", transcribe)
    monkeypatch.setattr(registry, "create_chat_model", lambda model: chat)
    await service.test_provider_connection(speech.provider_id, category=ModelCategory.STT)
    model, sample, _, mime = transcribe.await_args.args
    assert model.profile_id == speech.id and mime == "audio/wav" and sample.startswith(b"RIFF")
    chat.ainvoke.assert_not_awaited()
    await service.test_profile_connection(vision.id)
    image = chat.ainvoke.await_args.args[0][0].content[1]
    assert image["type"] == "image_url"
    png = base64.b64decode(image["image_url"]["url"].removeprefix("data:image/png;base64,"), validate=True)
    assert png.startswith(b"\x89PNG\r\n\x1a\n")
    assert min(struct.unpack_from(">II", png, 16)) > 10


async def test_speech_only_provider_probe_uses_transcription_and_redacts_failures(media_registry, monkeypatch):
    service, _, _, speech, vision = media_registry
    await service.delete_profile(vision.id)
    transcribe = AsyncMock(side_effect=RuntimeError("private provider details"))
    monkeypatch.setattr(registry, "transcribe_audio", transcribe)
    with pytest.raises(ValidationError, match="Connection test failed") as error:
        await service.test_provider_connection(speech.provider_id)
    assert "private provider details" not in str(error.value)
    assert transcribe.await_args.args[0].profile_id == speech.id


async def test_custom_vision_requires_server_probe_and_exact_binding(media_registry, monkeypatch):
    service, _, _, _, vision = media_registry
    target = await service._require_provider(vision.provider_id)
    request = CreateLLMModelProfileRequest(
        provider_id=target.id,
        name=uuid4().hex,
        category="vision",
        source="custom",
        model_id="test-custom",
    )
    # Bypass DTO filtering to exercise the application write boundary as well.
    request.params = {
        "input_modalities": ["text", "image"],
        "_verified_vision_binding": target.vision_binding(request.model_id),
    }
    with pytest.raises(ValidationError, match="Test and save"):
        await service.create_profile(request)

    probe = await service.prepare_capability_check(request)
    monkeypatch.setattr(registry, "probe_vision_input", AsyncMock())
    binding = await probe.verify()
    with pytest.raises(ValidationError, match="Test and save"):
        await service.create_profile(request.model_copy(update={"model_id": "changed"}), verified_binding=binding)
    profile = await service.create_profile(request, verified_binding=binding)
    assert profile.params == {"input_modalities": ["text", "image"]}
    defaults = UpdateLLMDefaultsRequest(vision_profile_id=profile.id)
    await service.update_defaults(defaults)
    assert (await service.resolve_default_vision_profile()).params == profile.params
    await service.update_provider(target.id, UpdateLLMProviderRequest(display_name=uuid4().hex))
    assert (await service.resolve_default_vision_profile()).model_id == request.model_id

    # Detect stale proof even when a change didn't go through the provider service.
    await service._profile_repo.update_profile(await service._require_profile(profile.id), model_id="changed")
    with pytest.raises(ValidationError, match="Test and save"):
        await service.update_defaults(defaults)
    with pytest.raises(ValidationError, match="Test and save"):
        await service.resolve_default_vision_profile()


@pytest.mark.parametrize(
    "changes",
    [
        {"api_base": "https://new.example.invalid/v1"},
        {"api_key": uuid4().hex},
        {"preset_key": None},
        {"type": "unsupported"},
    ],
)
async def test_provider_binding_changes_revoke_custom_vision(media_registry, monkeypatch, changes):
    service, _, _, _, vision = media_registry
    request = UpdateLLMModelProfileRequest(source="custom", catalog_model_key=None, model_id="test-custom")
    monkeypatch.setattr(registry, "probe_vision_input", AsyncMock())
    probe = await service.prepare_capability_check(request, profile_id=vision.id)
    await service.update_profile(vision.id, request, verified_binding=await probe.verify())
    defaults = UpdateLLMDefaultsRequest(vision_profile_id=vision.id)
    await service.update_defaults(defaults)
    assert (await service.resolve_default_vision_profile()).model_id == request.model_id
    await service.update_provider(vision.provider_id, UpdateLLMProviderRequest(**changes))
    with pytest.raises(ValidationError):
        await service.update_defaults(defaults)
    with pytest.raises(ValidationError):
        await service.resolve_default_vision_profile()
    await service.update_provider(
        vision.provider_id,
        UpdateLLMProviderRequest(api_base=probe.provider.api_base, preset_key="test", type="openai-compatible"),
    )
    with pytest.raises(ValidationError, match="Test and save"):
        await service.resolve_default_vision_profile()


@pytest.mark.parametrize(
    "changes",
    [
        {"source": "custom"},
        {"source": "custom", "catalog_model_key": ""},
        {"source": "invalid"},
        {"catalog_model_key": "test/test-text"},
        {"catalog_model_key": ""},
        {"model_id": "test-text"},
    ],
)
async def test_bad_vision_edits_never_fall_back_to_a_probe(media_registry, changes):
    service, _, _, _, vision = media_registry
    request = UpdateLLMModelProfileRequest(**changes)
    with pytest.raises(ValidationError):
        assert await service.prepare_capability_check(request, profile_id=vision.id) is None
        await service.update_profile(vision.id, request)


@pytest.mark.parametrize(
    ("status", "payload"),
    [
        (403, {"error": "private details"}),
        (200, {"choices": []}),
        (200, {"choices": [{"message": {"content": "OK"}}]}),
        (200, {"choices": [{"message": {"content": "red"}}]}),
    ],
)
async def test_failed_image_probe_rejects_generic_success_and_redacts_errors(monkeypatch, status, payload):
    transport = AsyncMock(return_value=(status, {}, payload))
    monkeypatch.setattr(vision_probe, "outbound_http_request", transport)
    with pytest.raises(ValidationError, match="Vision connection test failed") as error:
        await vision_probe.probe_vision_input(
            api_base="https://models.example.invalid/v1", api_key=uuid4().hex, model_id="test-model"
        )
    assert "private details" not in str(error.value)
    transport.assert_awaited_once()


async def test_provider_preset_null_clears_config_and_omission_preserves_it(media_registry):
    service, _, _, _, vision = media_registry
    provider_id = vision.provider_id
    await service.update_provider(provider_id, UpdateLLMProviderRequest(preset_key="bailian"))
    updated = await service.update_provider(provider_id, UpdateLLMProviderRequest(display_name=uuid4().hex))
    assert updated.preset_key == "bailian"
    assert (await service._require_provider(provider_id)).config == {"thinking_request_mode": "extra_body_thinking"}
    cleared = await service.update_provider(provider_id, UpdateLLMProviderRequest(preset_key=None))
    assert cleared.preset_key is None and cleared.embedding_api_base == updated.embedding_api_base
    assert (await service._require_provider(provider_id)).config is None


async def test_catalog_vision_and_speech_saves_require_the_same_capability_check(media_registry, monkeypatch):
    service, _, create, speech, vision = media_registry
    vision_probe_mock = AsyncMock()
    speech_probe = AsyncMock(return_value=("", 1))
    monkeypatch.setattr(registry, "probe_vision_input", vision_probe_mock)
    monkeypatch.setattr(registry, "transcribe_audio", speech_probe)

    vision_check = await service.prepare_capability_check(
        CreateLLMModelProfileRequest(
            provider_id=vision.provider_id,
            name=uuid4().hex,
            category="vision",
            model_id="test-vision",
            catalog_model_key="test/test-vision",
        )
    )
    speech_check = await service.prepare_capability_check(
        UpdateLLMModelProfileRequest(name=speech.name), profile_id=speech.id
    )
    assert vision_check is not None and speech_check is not None
    binding = await vision_check.verify()
    await speech_check.verify()
    vision_probe_mock.assert_awaited()
    speech_probe.assert_awaited()

    with pytest.raises(ValidationError, match="Test and save"):
        await service.create_profile(
            CreateLLMModelProfileRequest(
                provider_id=vision.provider_id,
                name=uuid4().hex,
                category="vision",
                model_id="test-vision",
                catalog_model_key="test/test-vision",
            )
        )
    created = await create("vision", "test-vision", catalog_model_key="test/test-vision", verified_binding=binding)
    assert created.source == "preset" and created.model_id == "test-vision"
