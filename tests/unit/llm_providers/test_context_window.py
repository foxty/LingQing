"""Unit tests for context window parsing and profile params seeding."""

from datetime import UTC, datetime

from apps.shared.llm_providers.context_window import (
    context_window_tokens,
    normalize_model_params,
    parse_context_window,
)
from apps.shared.llm_providers.domain import LLMModelProfileDomain, ModelProfileCategory, ModelProfileSource
from apps.shared.llm_providers.runtime_config import seed_params_from_catalog
from apps.shared.llm_providers.context_window import resolve_context_limits


def test_parse_context_window_accepts_int_and_strings():
    assert parse_context_window(131_072) == 131_072
    assert parse_context_window("1_000_000") == 1_000_000
    assert parse_context_window(0) is None
    assert parse_context_window("nope") is None


def test_context_window_tokens_uses_profile_override():
    assert context_window_tokens({"context_window": 200_000}) == 200_000
    assert context_window_tokens({}) == 128_000


def test_resolve_context_limits_reads_window_from_profile():
    limits = resolve_context_limits({"context_window": 200_000})
    assert limits.context_window == 200_000


def test_seed_params_from_catalog_includes_context_window():
    profile = LLMModelProfileDomain(
        id=0,
        tenant_id=1,
        provider_id=1,
        name="qwen-plus",
        category=ModelProfileCategory.LLM,
        model_id="qwen3.6-plus",
        params=None,
        reasoning_config=None,
        catalog_model_key="bailian/qwen3.6-plus",
        source=ModelProfileSource.PRESET,
        created_at=datetime.now(UTC),
        updated_at=datetime.now(UTC),
    )
    params = seed_params_from_catalog(profile, provider_preset_key="bailian")
    assert params is not None
    assert params["context_window"] == 1_000_000
    assert params["input_modalities"] == ["text", "image"]
    assert params["temperature"] == 0.2


def test_seed_params_from_catalog_omits_image_without_catalog_metadata():
    profile = LLMModelProfileDomain(
        id=0,
        tenant_id=1,
        provider_id=1,
        name="ernie",
        category=ModelProfileCategory.LLM,
        model_id="ernie-5.1",
        params=None,
        reasoning_config=None,
        catalog_model_key="baidu-qianfan/ernie-5.1",
        source=ModelProfileSource.PRESET,
        created_at=datetime.now(UTC),
        updated_at=datetime.now(UTC),
    )
    params = seed_params_from_catalog(profile, provider_preset_key="baidu-qianfan")
    assert params is not None
    assert "input_modalities" not in params


def test_normalize_model_params_coerces_context_window():
    assert normalize_model_params({"context_window": "262144"}) == {"context_window": 262144}
    assert normalize_model_params({"context_window": ""}) == {}


def test_normalize_model_params_coerces_input_modalities():
    assert normalize_model_params({"input_modalities": ["text", "image"]}) == {
        "input_modalities": ["text", "image"]
    }
    assert normalize_model_params({"input_modalities": ["text"]}) == {"input_modalities": ["text"]}
    assert normalize_model_params({"input_modalities": "image"}) == {}