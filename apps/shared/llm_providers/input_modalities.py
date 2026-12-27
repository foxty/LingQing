"""Resolve the input formats supported by an effective tenant LLM profile."""

from typing import Literal

from apps.shared.infra.llm.provider_catalog import get_provider_catalog
from apps.shared.llm_providers.catalog_dtos import ModelCategory
from apps.shared.llm_providers.domain import ModelProfileCategory, ResolvedModelConfig

InputModality = Literal["text", "image"]

TEXT_INPUT_MODALITIES: list[InputModality] = ["text"]
TEXT_AND_IMAGE_INPUT_MODALITIES: list[InputModality] = ["text", "image"]

__all__ = [
    "InputModality",
    "TEXT_AND_IMAGE_INPUT_MODALITIES",
    "TEXT_INPUT_MODALITIES",
    "model_input_modalities",
    "normalize_input_modalities",
]


def normalize_input_modalities(value: object) -> list[InputModality] | None:
    """Coerce stored or API params to canonical modality lists."""
    if not isinstance(value, list):
        return None
    return TEXT_AND_IMAGE_INPUT_MODALITIES if "image" in value else TEXT_INPUT_MODALITIES


def model_input_modalities(model: ResolvedModelConfig) -> list[InputModality]:
    if model.category not in (ModelProfileCategory.LLM, ModelProfileCategory.VISION):
        return []
    configured = (model.params or {}).get("input_modalities")
    if configured is not None:
        return _modalities(configured)
    catalog = get_provider_catalog()
    preset = catalog.get_profile(model.catalog_model_key) if model.catalog_model_key else None
    if (
        preset is None
        or preset.provider_key != model.provider_preset_key
        or preset.model_id != model.model_id
        or preset.category != ModelCategory.LLM
    ):
        preset = catalog.find_llm_profile(model.provider_preset_key, model.model_id)
    return _modalities((preset.metadata or {}).get("input_modalities") if preset else None)


def _modalities(values: object) -> list[InputModality]:
    normalized = normalize_input_modalities(values)
    if normalized is not None:
        return normalized
    return TEXT_INPUT_MODALITIES
