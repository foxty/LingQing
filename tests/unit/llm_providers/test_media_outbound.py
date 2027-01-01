"""STT and vision save/test enforce tenant outbound settings."""

from unittest.mock import AsyncMock, MagicMock, Mock
from uuid import uuid4

import pytest
import pytest_asyncio
from sqlalchemy.orm.attributes import flag_modified

from apps.shared.common.exceptions import ValidationError
from apps.shared.infra.db.models import Tenant
from apps.shared.infra.egress import transport
from apps.shared.infra.llm.provider_catalog import ProviderCatalog
from apps.shared.llm_providers import service as registry
from apps.shared.llm_providers.dtos import (
    CreateLLMModelProfileRequest,
    CreateLLMProviderRequest,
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
            api_key=uuid4().hex,
        )
    )
    speech = await service.create_profile(
        CreateLLMModelProfileRequest(
            name=uuid4().hex,
            provider_id=provider.id,
            category="stt",
            model_id="test-speech",
            catalog_model_key="test/test-speech",
        )
    )
    provider_domain = await service._require_provider(provider.id)
    vision = await service.create_profile(
        CreateLLMModelProfileRequest(
            name=uuid4().hex,
            provider_id=provider.id,
            category="vision",
            model_id="test-vision",
            catalog_model_key="test/test-vision",
        ),
        verified_binding=provider_domain.vision_binding("test-vision"),
    )
    return service, tenant, provider, speech, vision, async_db_session


async def _set_provider_base(service, provider, vision, api_base: str) -> None:
    await service.update_provider(provider.id, UpdateLLMProviderRequest(api_base=api_base))
    current = await service._require_provider(provider.id)
    profile = await service._require_profile(vision.id)
    await service.update_profile(
        vision.id,
        UpdateLLMModelProfileRequest(name=profile.name),
        verified_binding=current.vision_binding(profile.model_id),
    )


async def _set_egress(session, tenant: Tenant, *, enabled: bool, hosts: list[str]) -> None:
    tenant.config = {
        **(tenant.config or {}),
        "egress": {"internal_connectors_enabled": enabled, "allowed_destination_domains": hosts},
    }
    flag_modified(tenant, "config")
    await session.flush()


def _stub_successful_media_http(monkeypatch):
    connector = Mock(return_value=AsyncMock())
    client = MagicMock()
    request = MagicMock()
    client.return_value.__aenter__.return_value.request = request
    response = request.return_value.__aenter__.return_value
    response.status = 200
    response.headers = {}
    response.text = AsyncMock(return_value="")
    response.json = AsyncMock(
        return_value={"text": "spoken", "duration": 0.1, "choices": [{"message": {"content": "blue"}}]}
    )
    monkeypatch.setattr(transport, "aiohttp_connector_for_target", connector)
    monkeypatch.setattr(transport.aiohttp, "ClientSession", client)


async def _verify_media_save(service, speech, vision) -> None:
    speech_check = await service.prepare_capability_check(
        UpdateLLMModelProfileRequest(name=speech.name), profile_id=speech.id
    )
    vision_check = await service.prepare_capability_check(
        UpdateLLMModelProfileRequest(name=vision.name), profile_id=vision.id
    )
    assert speech_check is not None and vision_check is not None
    await speech_check.verify()
    await vision_check.verify()


@pytest.mark.parametrize("api_base", ["http://127.0.0.1:11434/v1", "http://localhost:11434/v1"])
async def test_media_save_and_test_reject_loopback(media_registry, api_base):
    service, _tenant, provider, speech, vision, _session = media_registry
    await _set_provider_base(service, provider, vision, api_base)
    with pytest.raises(ValidationError, match="127.0.0.1|localhost"):
        await _verify_media_save(service, speech, vision)
    with pytest.raises(ValidationError, match="127.0.0.1|localhost"):
        await service.test_profile_connection(speech.id)
    with pytest.raises(ValidationError, match="127.0.0.1|localhost"):
        await service.test_profile_connection(vision.id)


async def test_media_save_and_test_reject_private_host_when_internal_disabled(media_registry):
    service, _tenant, provider, speech, vision, _session = media_registry
    await _set_provider_base(service, provider, vision, "http://10.0.0.8/v1")
    with pytest.raises(ValidationError, match="private network"):
        await _verify_media_save(service, speech, vision)
    with pytest.raises(ValidationError, match="private network"):
        await service.test_profile_connection(speech.id)
    with pytest.raises(ValidationError, match="private network"):
        await service.test_profile_connection(vision.id)


async def test_media_save_and_test_reject_private_host_missing_from_allowed_hosts(media_registry):
    service, tenant, provider, speech, vision, session = media_registry
    await _set_provider_base(service, provider, vision, "http://10.0.0.8/v1")
    await _set_egress(session, tenant, enabled=True, hosts=["other.internal"])
    with pytest.raises(ValidationError, match="Allowed hosts"):
        await _verify_media_save(service, speech, vision)
    with pytest.raises(ValidationError, match="Allowed hosts"):
        await service.test_profile_connection(speech.id)
    with pytest.raises(ValidationError, match="Allowed hosts"):
        await service.test_profile_connection(vision.id)


async def test_media_save_and_test_allow_listed_private_host(media_registry, monkeypatch):
    service, tenant, provider, speech, vision, session = media_registry
    await _set_provider_base(service, provider, vision, "http://10.0.0.8/v1")
    await _set_egress(session, tenant, enabled=True, hosts=["10.0.0.8"])
    _stub_successful_media_http(monkeypatch)
    await _verify_media_save(service, speech, vision)
    assert await service.test_profile_connection(speech.id) == "Connection test passed"
    assert await service.test_profile_connection(vision.id) == "Connection test passed"


async def test_media_save_and_test_allow_public_host_without_listing(media_registry, monkeypatch):
    service, tenant, provider, speech, vision, session = media_registry
    await _set_provider_base(service, provider, vision, "http://93.184.216.34/v1")
    await _set_egress(session, tenant, enabled=True, hosts=["other.internal"])
    _stub_successful_media_http(monkeypatch)
    await _verify_media_save(service, speech, vision)
    assert await service.test_profile_connection(speech.id) == "Connection test passed"
    assert await service.test_profile_connection(vision.id) == "Connection test passed"
