"""Platform catalog DTOs (providers.yaml presets)."""

from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from apps.shared.llm_providers.runtime_types import ThinkingRequestMode


class ModelCategory(StrEnum):
    """Catalog filters, including the vision view of image-capable LLMs."""

    LLM = "llm"
    EMBEDDING = "embedding"
    STT = "stt"
    VISION = "vision"


class CatalogThinkingEffortOptionDTO(BaseModel):
    """providers.yaml entry: ``{ name, value }`` or string wire value only."""

    name: str | None = None
    value: str


class CatalogModelMetadataDTO(BaseModel):
    """Known keys from ``providers.yaml`` ``llm_models[].metadata`` (extensible)."""

    model_config = ConfigDict(extra="allow")

    context_window: int | None = Field(
        default=None,
        description="Total context tokens; copied to profile params.context_window on seed",
    )
    supports_thinking: bool | None = None
    input_modalities: list[Literal["text", "image"]] | None = None
    thinking_effort_options: list[str | CatalogThinkingEffortOptionDTO] | None = None
    default_thinking_effort: str | None = None
    exposes_thinking_content: bool | None = None


class CatalogProviderMetadataDTO(BaseModel):
    """Known keys from ``providers.yaml`` ``providers[].metadata`` (extensible)."""

    model_config = ConfigDict(extra="allow")

    thinking_request_mode: ThinkingRequestMode | None = None


class ProviderDTO(BaseModel):
    """Provider information for model selection."""

    key: str | None = Field(default=None, description="Stable preset key from providers.yaml")
    provider: str = Field(..., description="Provider key (e.g., 'bailian')")
    name: str = Field(..., description="Provider display name (e.g., '阿里云百炼')")
    type: str = Field(..., description="Provider type: openai-compatible")
    api_base: str | None = Field(default=None, description="Default API base URL for this provider")
    api_base_env: str | None = Field(default=None, description="Environment variable name for API base")


class ModelDTO(BaseModel):
    """Model information for selection."""

    key: str = Field(..., description="Model key for reference")
    name: str = Field(..., description="Model display name")
    model_id: str = Field(..., description="Model identifier sent to API")
    default_params: dict | None = Field(default=None, description="Default model parameters")
    metadata: CatalogModelMetadataDTO | None = None
    category: str | None = Field(default=None, description="Model category when filtered")


class ProviderWithModelsDTO(BaseModel):
    """Provider with its available models."""

    key: str | None = Field(default=None, description="Stable preset key from providers.yaml")
    provider: str = Field(..., description="Provider key")
    name: str = Field(..., description="Provider display name")
    type: str = Field(..., description="Provider type")
    api_base: str | None = Field(default=None, description="Default API base URL")
    api_base_env: str | None = Field(default=None, description="Environment variable for API base")
    metadata: CatalogProviderMetadataDTO | None = None
    models: list[ModelDTO] = Field(default_factory=list, description="Available models for this provider")


class ProviderWithModelsByCategoryDTO(BaseModel):
    """Provider with its models filtered by category."""

    key: str | None = Field(default=None, description="Stable preset key from providers.yaml")
    provider: str = Field(..., description="Provider key")
    name: str = Field(..., description="Provider display name")
    type: str = Field(..., description="Provider type")
    api_base: str | None = Field(default=None, description="Default API base URL")
    api_base_env: str | None = Field(default=None, description="Environment variable for API base")
    embedding_api_base: str | None = Field(default=None, description="Default Embedding API base URL")
    metadata: CatalogProviderMetadataDTO | None = None
    models: list[ModelDTO] = Field(
        default_factory=list, description="Available models for this provider (filtered by category)"
    )
