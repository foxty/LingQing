"""Catalog API DTO validation."""

from apps.shared.llm_providers.catalog_dtos import ModelDTO, ProviderWithModelsByCategoryDTO


def test_model_dto_coerces_metadata():
    dto = ModelDTO(
        key="bailian/qwen3.6-plus",
        name="qwen3.6-plus",
        model_id="qwen3.6-plus",
        metadata={
            "context_window": 1_000_000,
            "supports_thinking": True,
            "thinking_effort_options": ["low", {"name": "Off", "value": "none"}],
        },
    )
    assert dto.metadata is not None
    assert dto.metadata.context_window == 1_000_000
    assert dto.metadata.supports_thinking is True
    options = dto.metadata.thinking_effort_options
    assert options is not None
    assert options[0] == "low"
    assert options[1].value == "none"  # type: ignore[union-attr]


def test_provider_with_models_metadata():
    dto = ProviderWithModelsByCategoryDTO(
        provider="bailian",
        name="Bailian",
        type="openai-compatible",
        metadata={"thinking_request_mode": "extra_body_thinking"},
        models=[],
    )
    assert dto.metadata is not None
    assert dto.metadata.thinking_request_mode == "extra_body_thinking"