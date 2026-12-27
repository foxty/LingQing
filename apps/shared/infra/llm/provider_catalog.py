"""Provider catalog - loads platform preset providers/models from YAML.

Read-only catalog for UI wizards and preset selection. Tenant credentials and
model profiles are stored in DB (llm_providers / llm_model_profiles).
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any

import yaml  # type: ignore[import-untyped]

from apps.shared.infra.llm.model_profile import ModelProfile
from apps.shared.infra.logging import get_logger
from apps.shared.llm_providers.catalog_dtos import ModelCategory

logger = get_logger(__name__)

_DEFAULT_CONFIG_NAMES = ("providers.yaml", "models.yaml")


@dataclass(frozen=True)
class ProviderPreset:
    """Platform-level provider preset from catalog YAML."""

    key: str
    name: str
    type: str
    api_base: str | None = None
    embedding_api_base: str | None = None
    api_base_env: str | None = None
    default_params: dict[str, Any] = field(default_factory=dict)
    metadata: dict[str, Any] = field(default_factory=dict)


def _slugify(value: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-")
    return slug or "custom"


def _resolve_config_path(config_path: str | Path | None) -> Path:
    if config_path is not None:
        return Path(config_path)
    base_dir = Path(__file__).parent
    for name in _DEFAULT_CONFIG_NAMES:
        candidate = base_dir / name
        if candidate.exists():
            return candidate
    return base_dir / _DEFAULT_CONFIG_NAMES[0]


class ProviderCatalog:
    """Platform provider/model catalog backed by providers.yaml."""

    def __init__(self, config_path: str | Path | None = None):
        self.config_path = _resolve_config_path(config_path)
        self._presets: dict[str, ProviderPreset] = {}
        self._profiles: dict[str, ModelProfile] = {}
        # Category → "provider_key/model_key" → active profile. Vision is a filtered view of LLMs.
        self._profiles_by_category: dict[ModelCategory, dict[str, ModelProfile]] = {
            ModelCategory.LLM: self._profiles,
            ModelCategory.EMBEDDING: {},
            ModelCategory.STT: {},
        }
        self._load_config()

    def _load_config(self) -> None:
        if not self.config_path.exists():
            logger.warning("Provider catalog file not found: %s", self.config_path)
            return

        with open(self.config_path) as f:
            config = yaml.safe_load(f) or {}

        global_default_params = config.get("default_params", {}) or {}
        providers = config.get("providers", []) or []
        if not providers:
            raise ValueError(f"Invalid {self.config_path.name}: 'providers' is required and must be non-empty")

        for provider_data in providers:
            display_name = provider_data.get("name") or provider_data.get("provider")
            if not display_name:
                raise ValueError("Invalid provider config: 'name' or 'provider' is required")

            preset_key = provider_data.get("key") or _slugify(display_name)
            provider_type = provider_data.get("type", "openai-compatible")
            provider_api_base = provider_data.get("api_base")
            provider_api_base_env = provider_data.get("api_base_env")
            provider_embedding_api_base = provider_data.get("embedding_api_base")
            provider_default_params = provider_data.get("default_params", {}) or {}
            inherited_defaults = {**global_default_params, **provider_default_params}

            preset = ProviderPreset(
                key=preset_key,
                name=display_name,
                type=provider_type,
                api_base=provider_api_base,
                embedding_api_base=provider_embedding_api_base,
                api_base_env=provider_api_base_env,
                default_params=inherited_defaults,
                metadata=provider_data.get("metadata") or {},
            )

            self._presets[preset_key] = preset
            for category in self._profiles_by_category:
                self._load_models_for_provider(provider_data=provider_data, preset=preset, category=category)

        logger.debug(
            "Loaded catalog models by category: %s from %s",
            {category.value: len(profiles) for category, profiles in self._profiles_by_category.items()},
            self.config_path.name,
        )

    def _load_models_for_provider(
        self,
        *,
        provider_data: dict[str, Any],
        preset: ProviderPreset,
        category: ModelCategory,
    ) -> None:
        models_key = f"{category.value}_models"
        inherited_defaults = {} if category == ModelCategory.STT else preset.default_params
        embedding_api_base = preset.embedding_api_base if category == ModelCategory.EMBEDDING else None
        for model_entry in provider_data.get(models_key, []) or []:
            if isinstance(model_entry, str):
                model_id = model_entry
                model_key = model_entry
                model_data: dict[str, Any] = {
                    "key": model_key,
                    "name": model_id,
                    "model_id": model_id,
                }
            else:
                model_data = dict(model_entry)
                model_key = model_data.get("key") or model_data.get("model_id")
                if not model_key:
                    raise ValueError(f"Invalid model config under {preset.key}: 'key' or 'model_id' is required")
                if not model_data.get("name"):
                    model_data["name"] = model_data.get("model_id") or model_key

            merged_model_data = {
                **model_data,
                "category": category,
                "key": f"{preset.key}/{model_key}",
                "provider": preset.name,
                "provider_key": preset.key,
                "api_base": model_data.get("api_base", embedding_api_base or preset.api_base),
                "api_base_env": model_data.get("api_base_env", preset.api_base_env),
                "embedding_api_base": embedding_api_base,
                "default_params": {
                    **inherited_defaults,
                    **(model_data.get("default_params", {}) or {}),
                },
                "metadata": model_data.get("metadata") or {},
            }

            profile = ModelProfile(**merged_model_data)
            if profile.is_active():
                if self.get_profile(profile.key) is not None:
                    raise ValueError(f"Duplicate catalog model key: {profile.key}")
                self._profiles_by_category[category][profile.key] = profile

    def get_preset(self, preset_key: str) -> ProviderPreset | None:
        return self._presets.get(preset_key)

    def list_presets(self) -> list[ProviderPreset]:
        return sorted(self._presets.values(), key=lambda preset: preset.name)

    def list_providers(self) -> list[dict[str, Any]]:
        """List all provider presets with LLM catalog models (models may be empty)."""
        grouped = self._group_profiles(self._profiles)
        return [
            self._preset_entry(preset, grouped.get(preset.key, []))
            for preset in sorted(self._presets.values(), key=lambda item: item.name)
        ]

    def list_providers_by_category(self, category: ModelCategory) -> list[dict[str, Any]]:
        return self._build_providers_list(self._profiles_for_category(category))

    def _profiles_for_category(self, category: ModelCategory) -> dict[str, ModelProfile]:
        if category != ModelCategory.VISION:
            return self._profiles_by_category[category]
        # Only project the response; lookups by the original key must still resolve an LLM.
        return {
            key: replace(profile, category=ModelCategory.VISION, default_params={})
            for key, profile in self._profiles.items()
            if isinstance(modalities := profile.metadata.get("input_modalities"), list) and "image" in modalities
        }

    @staticmethod
    def _group_profiles(profiles_map: dict[str, ModelProfile]) -> dict[str, list[ModelProfile]]:
        grouped: dict[str, list[ModelProfile]] = {}
        for profile in profiles_map.values():
            grouped.setdefault(profile.provider_key or profile.provider, []).append(profile)
        return grouped

    def _preset_entry(self, preset: ProviderPreset, profiles: list[ModelProfile]) -> dict[str, Any]:
        first_profile = profiles[0] if profiles else None
        return {
            "key": preset.key,
            "provider": preset.key,
            "name": preset.name,
            "type": preset.type,
            "api_base": preset.api_base or (first_profile.api_base if first_profile else None),
            "embedding_api_base": preset.embedding_api_base
            or (getattr(first_profile, "embedding_api_base", None) if first_profile else None),
            "metadata": preset.metadata,
            "models": [self._profile_summary(profile) for profile in profiles],
        }

    @staticmethod
    def _profile_summary(profile: ModelProfile) -> dict[str, Any]:
        return {
            "key": profile.key,
            "name": profile.name,
            "model_id": profile.model_id,
            "default_params": profile.default_params,
            "metadata": profile.metadata,
            "category": profile.category.value,
        }

    def _build_providers_list(self, profiles_map: dict[str, ModelProfile]) -> list[dict[str, Any]]:
        grouped = self._group_profiles(profiles_map)

        result: list[dict[str, Any]] = []
        for preset_key in sorted(
            grouped.keys(), key=lambda key: self._presets.get(key, ProviderPreset(key, key, "openai-compatible")).name
        ):
            preset = self._presets.get(preset_key)
            if preset is None:
                continue
            result.append(self._preset_entry(preset, grouped[preset_key]))

        return result

    def list_models(self, category: ModelCategory, provider: str | None = None) -> list[dict[str, Any]]:
        return [
            self._profile_summary(profile)
            for profile in self._profiles_for_category(category).values()
            if not provider or provider in (profile.provider_key, profile.provider)
        ]

    def get_profile(self, catalog_model_key: str) -> ModelProfile | None:
        for profiles in self._profiles_by_category.values():
            if profile := profiles.get(catalog_model_key):
                return profile
        return None

    def find_llm_profile(self, preset_key: str | None, model_id: str) -> ModelProfile | None:
        """Match tenant profile to catalog by provider preset and API model id."""
        if not preset_key or not model_id:
            return None
        for profile in self._profiles.values():
            if profile.provider_key == preset_key and profile.model_id == model_id:
                return profile
        return None


_catalog: ProviderCatalog | None = None


def get_provider_catalog() -> ProviderCatalog:
    global _catalog
    if _catalog is None:
        _catalog = ProviderCatalog()
    return _catalog
