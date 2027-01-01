"""Media catalog presets at the runtime configuration and model construction boundaries."""

from dataclasses import replace
from datetime import UTC, datetime
from unittest.mock import patch

import pytest

from apps.shared.common.exceptions import ValidationError
from apps.shared.infra.llm.llm_model_resolver import create_chat_model
from apps.shared.llm_providers.domain import (
    LLMModelProfileDomain,
    ModelProfileCategory,
    ModelProfileSource,
    ResolvedModelConfig,
)
from apps.shared.llm_providers.input_modalities import model_input_modalities
from apps.shared.llm_providers.runtime_config import seed_params_from_catalog, seed_reasoning_config_from_catalog


@pytest.mark.parametrize(
    ("category", "preset", "model_id"),
    [
        (ModelProfileCategory.VISION, "bailian", "qwen3.6-plus"),
        (ModelProfileCategory.STT, "openai", "whisper-1"),
    ],
)
def test_media_profiles_do_not_seed_chat_settings(category, preset, model_id):
    now = datetime.now(UTC)
    profile = LLMModelProfileDomain(
        id=1,
        tenant_id=1,
        provider_id=1,
        name="test-media",
        category=category,
        model_id=model_id,
        params=None,
        reasoning_config=None,
        catalog_model_key=f"{preset}/{model_id}",
        source=ModelProfileSource.PRESET,
        created_at=now,
        updated_at=now,
    )
    assert seed_params_from_catalog(profile, provider_preset_key=preset) is None
    assert seed_reasoning_config_from_catalog(profile, provider_preset_key=preset) is None


@pytest.fixture
def vision_model():
    return ResolvedModelConfig(
        profile_id=1,
        profile_name="test-vision",
        category=ModelProfileCategory.VISION,
        model_id="qwen3.6-plus",
        params={"temperature": 0.5, "max_tokens": 1024, "top_p": 0.9},
        provider_id=1,
        provider_display_name="test-provider",
        provider_type="openai-compatible",
        provider_preset_key="bailian",
        api_base="https://example.invalid/v1",
        api_key="",
        catalog_model_key="bailian/qwen3.6-plus",
        provider_config={"thinking_request_mode": "reasoning_effort"},
        reasoning_config={"supports_thinking": True, "thinking_effort_options": [{"name": "High", "value": "high"}]},
    )


def test_vision_modalities_use_matching_llm_and_respect_overrides(vision_model):
    assert model_input_modalities(vision_model) == ["text", "image"]
    assert model_input_modalities(replace(vision_model, catalog_model_key=None)) == ["text", "image"]
    assert model_input_modalities(replace(vision_model, model_id="unknown")) == ["text"]
    assert model_input_modalities(replace(vision_model, params={"input_modalities": ["text"]})) == ["text"]
    assert model_input_modalities(replace(vision_model, category=ModelProfileCategory.STT)) == []


def test_only_llm_forwards_chat_params(vision_model):
    with patch("langchain_openai.ChatOpenAI") as chat:
        create_chat_model(vision_model, thinking_effort="high")
        chat.assert_called_once_with(
            model=vision_model.model_id,
            api_key=vision_model.api_key,
            base_url=vision_model.api_base,
            stream_usage=False,
        )
        create_chat_model(replace(vision_model, category=ModelProfileCategory.LLM), thinking_effort="high")
        assert chat.call_args.kwargs["reasoning_effort"] == "high"
        assert chat.call_args.kwargs["temperature"] == 0.5
        assert chat.call_args.kwargs["top_p"] == 0.9
        assert chat.call_args.kwargs["max_tokens"] == 1024


def test_llm_client_has_short_connect_timeout_and_separate_read_budget(vision_model):
    model = create_chat_model(replace(vision_model, category=ModelProfileCategory.LLM, api_key="test-only"))
    client = model.root_async_client
    assert client.timeout.connect == 5.0
    assert client.timeout.read == 180.0
    assert client.max_retries == 1


@pytest.mark.parametrize("category", [ModelProfileCategory.STT, ModelProfileCategory.EMBEDDING])
def test_reject_non_chat_models(vision_model, category):
    with pytest.raises(ValidationError, match=category.value):
        create_chat_model(replace(vision_model, category=category))
