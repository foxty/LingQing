"""Shared application service for tenant LLM provider registry.

Used by tenant settings APIs and agent runtime resolution (Phase 2).
"""

from __future__ import annotations

import io
import wave
from copy import deepcopy
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm.attributes import flag_modified

from apps.shared.common.exceptions import ResourceNotFoundError, ValidationError
from apps.shared.common.secrets.secret_wire import mask_secret_for_display
from apps.shared.infra.crypto.field_cipher import FieldCipher
from apps.shared.infra.db.models import Tenant
from apps.shared.infra.egress.profile import OutboundHttpProfile
from apps.shared.infra.llm.llm_model_resolver import create_chat_model, create_embeddings
from apps.shared.infra.llm.provider_catalog import get_provider_catalog
from apps.shared.infra.llm.transcription import transcribe_audio
from apps.shared.infra.llm.vision_probe import probe_vision_input
from apps.shared.infra.logging import get_logger
from apps.shared.llm_providers.catalog_dtos import ModelCategory
from apps.shared.llm_providers.context_window import normalize_model_params
from apps.shared.llm_providers.domain import (
    LLMDefaults,
    LLMModelProfileDomain,
    LLMProviderDomain,
    ModelProfileCategory,
    ModelProfileSource,
    ResolvedModelConfig,
)
from apps.shared.llm_providers.dtos import (
    CreateLLMModelProfileRequest,
    CreateLLMProviderRequest,
    LLMDefaultsResponseDTO,
    LLMModelProfileResponseDTO,
    LLMProviderResponseDTO,
    UpdateLLMDefaultsRequest,
    UpdateLLMModelProfileRequest,
    UpdateLLMProviderRequest,
)
from apps.shared.llm_providers.reasoning_options import normalize_reasoning_config
from apps.shared.llm_providers.repository import _UNSET, LLMModelProfileRepository, LLMProviderRepository
from apps.shared.llm_providers.runtime_config import (
    seed_params_from_catalog,
    seed_provider_config_from_catalog,
    seed_reasoning_config_from_catalog,
)
from apps.shared.llm_providers.runtime_types import ModelParams
from apps.shared.tenant.egress_policy import (
    TenantEgressConfig,
    prepare_media_outbound_profile,
    tenant_egress_from_config,
)

logger = get_logger(__name__)

_MEDIA_CATEGORIES = {ModelProfileCategory.STT, ModelProfileCategory.VISION}
_VISION_BINDING = "_verified_vision_binding"


@dataclass(frozen=True, repr=False)
class VisionCapabilityCheck:
    """Detached provider snapshot. Only a successful image check returns a binding for the write."""

    provider: LLMProviderDomain
    model_id: str
    egress: TenantEgressConfig

    async def verify(self) -> str:
        profile = await prepare_media_outbound_profile(self.provider.api_base, self.egress)
        await probe_vision_input(
            api_base=self.provider.api_base,
            api_key=FieldCipher().decrypt(self.provider.api_key_encrypted),
            model_id=self.model_id,
            profile=profile,
        )
        return self.provider.vision_binding(self.model_id)


@dataclass(frozen=True, repr=False)
class SpeechCapabilityCheck:
    """Detached provider snapshot. A successful transcription check allows the write."""

    provider: LLMProviderDomain
    model_id: str
    egress: TenantEgressConfig

    async def verify(self) -> None:
        profile = await prepare_media_outbound_profile(self.provider.api_base, self.egress)
        await transcribe_audio(
            ResolvedModelConfig(
                profile_id=0,
                profile_name="speech-check",
                category=ModelProfileCategory.STT,
                model_id=self.model_id,
                params=None,
                provider_id=self.provider.id,
                provider_display_name=self.provider.display_name,
                provider_type=self.provider.type,
                provider_preset_key=self.provider.preset_key,
                api_base=self.provider.api_base,
                api_key=FieldCipher().decrypt(self.provider.api_key_encrypted),
            ),
            _speech_test_sample(),
            "test.wav",
            "audio/wav",
            profile=profile,
        )


def _public_params(profile: LLMModelProfileDomain) -> dict[str, Any] | None:
    if profile.category != ModelProfileCategory.VISION or not profile.params:
        return profile.params
    return {k: v for k, v in profile.params.items() if k in ModelParams.__annotations__} or None


def _profile_source(value: str) -> ModelProfileSource:
    try:
        return ModelProfileSource(value)
    except ValueError as exc:
        raise ValidationError("Invalid model profile source") from exc


def _matches_catalog_model(profile: LLMModelProfileDomain, provider: LLMProviderDomain) -> bool:
    catalog = get_provider_catalog()
    # Legacy providers without a stored preset use the same exact endpoint match as the registry UI.
    preset_key = provider.preset_key
    if preset_key is None:
        preset_key = next(
            (preset.key for preset in catalog.list_presets() if preset.api_base == provider.api_base), None
        )
    if not (preset_key and catalog.get_preset(preset_key) and profile.source == ModelProfileSource.PRESET):
        return False
    models = catalog.list_models(ModelCategory(profile.category.value), provider=preset_key)
    return any(
        entry["model_id"] == profile.model_id
        and (profile.catalog_model_key is None or entry["key"] == profile.catalog_model_key)
        for entry in models
    )


def _validate_media_profile(
    profile: LLMModelProfileDomain, provider: LLMProviderDomain, *, preparing_capability_check: bool = False
) -> None:
    """Require a matching catalog entry when preset, and a current vision binding after save."""
    if profile.category not in _MEDIA_CATEGORIES:
        return
    if not profile.model_id.strip():
        raise ValidationError("Model ID is required")
    if profile.category == ModelProfileCategory.STT:
        if profile.catalog_model_key or profile.source == ModelProfileSource.PRESET:
            if not _matches_catalog_model(profile, provider):
                raise ValidationError("Select a matching stt catalog model for this provider")
        if preparing_capability_check:
            if provider.type != "openai-compatible":
                raise ValidationError("Speech profiles require an OpenAI-compatible provider")
            if not provider.is_active():
                raise ValidationError("Cannot test a disabled provider")
        return
    modalities = (profile.params or {}).get("input_modalities")
    if modalities is not None and "image" not in modalities:
        raise ValidationError("Vision profiles must support image input")
    if profile.is_custom_vision():
        if profile.catalog_model_key is not None:
            raise ValidationError("Custom vision profiles cannot specify a catalog model key")
    elif not _matches_catalog_model(profile, provider):
        raise ValidationError("Select a matching vision catalog model for this provider")
    if provider.type != "openai-compatible":
        raise ValidationError("Vision profiles require an OpenAI-compatible provider")
    if not provider.is_active():
        raise ValidationError("Cannot test a disabled provider")
    if provider.preset_key is not None and get_provider_catalog().get_preset(provider.preset_key) is None:
        raise ValidationError("Unknown provider catalog preset")
    if not preparing_capability_check and (profile.params or {}).get(_VISION_BINDING) != provider.vision_binding(
        profile.model_id
    ):
        raise ValidationError("Test and save this vision profile for the current provider first")


def _validated_draft(
    draft: LLMModelProfileDomain, provider: LLMProviderDomain, verified_binding: str | None
) -> LLMModelProfileDomain:
    # Rebuild from public fields, even when the edit omitted params or came from a non-HTTP caller.
    if draft.category == ModelProfileCategory.VISION:
        params = _public_params(draft)
        if verified_binding:
            params = {**(params or {}), _VISION_BINDING: verified_binding}
        draft = replace(draft, params=params)
    _validate_media_profile(draft, provider)
    return draft


def _edited_profile(profile: LLMModelProfileDomain, request: UpdateLLMModelProfileRequest) -> LLMModelProfileDomain:
    changes = request.model_dump(include={"catalog_model_key", "params"}, exclude_unset=True)
    if request.reset_runtime_from_catalog:
        changes["params"] = None
    if request.source is not None:
        changes["source"] = _profile_source(request.source)
    if request.model_id is not None:
        changes["model_id"] = request.model_id
    return replace(profile, **changes)


def _speech_test_sample() -> bytes:
    """One second of synthetic mono silence for the transcription connection check."""
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as clip:
        clip.setparams((1, 2, 16000, 0, "NONE", "NONE"))
        clip.writeframes(bytes(32000))
    return buffer.getvalue()


class LLMProviderConfigService:
    """Tenant-scoped LLM provider and model profile management."""

    def __init__(self, tenant_id: int, db: AsyncSession):
        self.tenant_id = tenant_id
        self.db = db
        self._cipher = FieldCipher()
        self._provider_repo = LLMProviderRepository(db)
        self._profile_repo = LLMModelProfileRepository(db)

    async def resolve_for_agent(self, model_profile_id: int | None, *, mini: bool = False) -> ResolvedModelConfig:
        if model_profile_id is not None:
            profile = await self._require_profile(model_profile_id)
            if profile.category != ModelProfileCategory.LLM:
                raise ValidationError("Agent model profile must have category 'llm'")
            return await self.resolve_profile(model_profile_id)
        return await self.resolve_default_llm_profile(mini=mini)

    # ---------- Providers ----------

    async def list_providers(self) -> list[LLMProviderResponseDTO]:
        providers = await self._provider_repo.list_providers(self.tenant_id)
        return [self._provider_to_dto(provider) for provider in providers]

    async def create_provider(self, request: CreateLLMProviderRequest) -> LLMProviderResponseDTO:
        if not request.api_key:
            raise ValidationError("api_key is required when creating a provider")

        existing = await self._provider_repo.get_by_display_name(self.tenant_id, request.display_name)
        if existing:
            raise ValidationError(f"Provider '{request.display_name}' already exists")

        preset = get_provider_catalog().get_preset(request.preset_key) if request.preset_key else None
        embedding_api_base = request.embedding_api_base or (preset.embedding_api_base if preset else None)

        provider_config = seed_provider_config_from_catalog(request.preset_key)

        provider = await self._provider_repo.create_provider(
            tenant_id=self.tenant_id,
            display_name=request.display_name,
            preset_key=request.preset_key,
            type=request.type,
            api_base=request.api_base,
            embedding_api_base=embedding_api_base,
            api_key_encrypted=self._cipher.encrypt(request.api_key),
            config=provider_config,
        )
        return self._provider_to_dto(provider)

    async def update_provider(self, provider_id: int, request: UpdateLLMProviderRequest) -> LLMProviderResponseDTO:
        provider = await self._require_provider(provider_id, for_update=True)
        encrypted_key = self._cipher.encrypt(request.api_key) if request.api_key else None

        update_kwargs: dict[str, object] = {
            "display_name": request.display_name,
            "type": request.type,
            "api_base": request.api_base,
            "api_key_encrypted": encrypted_key,
            "status": request.status,
        }
        if "preset_key" in request.model_fields_set:
            update_kwargs["preset_key"] = request.preset_key
            update_kwargs["config"] = seed_provider_config_from_catalog(request.preset_key)
        if "embedding_api_base" in request.model_fields_set:
            update_kwargs["embedding_api_base"] = request.embedding_api_base

        updated = await self._provider_repo.update_provider(provider, **update_kwargs)
        # Retire the proof even if a later edit restores the old endpoint.
        if provider.vision_binding("") != updated.vision_binding(""):
            profiles = await self._profile_repo.list_profiles(self.tenant_id, category=ModelProfileCategory.VISION)
            for profile in profiles:
                if profile.provider_id == provider_id and _VISION_BINDING in (profile.params or {}):
                    await self._profile_repo.update_profile(profile, params=_public_params(profile))
        return self._provider_to_dto(updated)

    async def delete_provider(self, provider_id: int) -> None:
        await self._require_provider(provider_id)
        profile_count = await self._profile_repo.count_profiles_for_provider(self.tenant_id, provider_id)
        if profile_count:
            raise ValidationError("Cannot delete provider while model profiles still reference it")

        await self._provider_repo.delete_provider(self.tenant_id, provider_id)

    # ---------- Profiles ----------

    async def list_profiles(self, *, category: ModelProfileCategory | None = None) -> list[LLMModelProfileResponseDTO]:
        profiles = await self._profile_repo.list_profiles(self.tenant_id, category=category)
        return [self._profile_to_dto(profile) for profile in profiles]

    def _new_profile(self, request: CreateLLMModelProfileRequest) -> LLMModelProfileDomain:
        return LLMModelProfileDomain(
            id=0,
            tenant_id=self.tenant_id,
            provider_id=request.provider_id,
            name=request.name,
            category=request.category,
            model_id=request.model_id,
            params=request.params,
            reasoning_config=None,
            catalog_model_key=request.catalog_model_key,
            source=_profile_source(request.source),
            created_at=datetime.now(UTC),
            updated_at=datetime.now(UTC),
        )

    async def prepare_capability_check(
        self, request: CreateLLMModelProfileRequest | UpdateLLMModelProfileRequest, *, profile_id: int | None = None
    ) -> VisionCapabilityCheck | SpeechCapabilityCheck | None:
        if isinstance(request, CreateLLMModelProfileRequest):
            if request.category not in _MEDIA_CATEGORIES:
                return None
            draft = self._new_profile(request)
        else:
            assert profile_id is not None
            draft = _edited_profile(await self._require_profile(profile_id), request)
            if draft.category not in _MEDIA_CATEGORIES:
                return None
        provider = await self._require_provider(draft.provider_id)
        _validate_media_profile(draft, provider, preparing_capability_check=True)
        egress = await self.tenant_egress_config()
        if draft.category == ModelProfileCategory.VISION:
            return VisionCapabilityCheck(provider, draft.model_id, egress)
        return SpeechCapabilityCheck(provider, draft.model_id, egress)

    async def create_profile(
        self, request: CreateLLMModelProfileRequest, *, verified_binding: str | None = None
    ) -> LLMModelProfileResponseDTO:
        existing = await self._profile_repo.get_by_name(self.tenant_id, request.name)
        if existing:
            raise ValidationError(f"Model profile '{request.name}' already exists")

        provider = await self._require_provider(
            request.provider_id, for_update=verified_binding is not None or request.category in _MEDIA_CATEGORIES
        )
        preset_key = provider.preset_key.strip() if provider.preset_key and provider.preset_key.strip() else None
        draft = _validated_draft(self._new_profile(request), provider, verified_binding)
        public_params = _public_params(draft) if draft.category == ModelProfileCategory.VISION else draft.params
        params = (
            dict(public_params) if public_params else seed_params_from_catalog(draft, provider_preset_key=preset_key)
        )
        if draft.category == ModelProfileCategory.VISION and verified_binding:
            params = {**(params or {}), _VISION_BINDING: verified_binding}
        params = normalize_model_params(params)
        reasoning_config = (
            dict(request.reasoning_config)
            if request.reasoning_config is not None
            else seed_reasoning_config_from_catalog(draft, provider_preset_key=preset_key)
        )
        reasoning_config = normalize_reasoning_config(reasoning_config)

        profile = await self._profile_repo.create_profile(
            tenant_id=self.tenant_id,
            provider_id=request.provider_id,
            name=request.name,
            category=request.category,
            model_id=request.model_id,
            params=params,
            reasoning_config=reasoning_config,
            catalog_model_key=request.catalog_model_key,
            source=draft.source,
        )
        return self._profile_to_dto(profile)

    async def update_profile(
        self, profile_id: int, request: UpdateLLMModelProfileRequest, *, verified_binding: str | None = None
    ) -> LLMModelProfileResponseDTO:
        profile = await self._require_profile(profile_id)
        if profile.category in _MEDIA_CATEGORIES:
            provider = await self._require_provider(profile.provider_id, for_update=True)
            profile = await self._require_profile(profile_id)
        profile_for_catalog = _edited_profile(profile, request)
        if profile.category in _MEDIA_CATEGORIES:
            profile_for_catalog = _validated_draft(profile_for_catalog, provider, verified_binding)

        catalog_model_key: object = _UNSET
        if "catalog_model_key" in request.model_fields_set:
            catalog_model_key = request.catalog_model_key

        params: dict[str, Any] | None | object = _UNSET
        reasoning_config: dict[str, Any] | None | object = _UNSET
        if request.reset_runtime_from_catalog:
            provider = await self._require_provider(profile.provider_id)
            preset_key = provider.preset_key.strip() if provider.preset_key and provider.preset_key.strip() else None
            params = normalize_model_params(
                seed_params_from_catalog(profile_for_catalog, provider_preset_key=preset_key)
            )
            reasoning_config = normalize_reasoning_config(
                seed_reasoning_config_from_catalog(profile_for_catalog, provider_preset_key=preset_key)
            )
            await self._provider_repo.update_provider(
                provider,
                config=seed_provider_config_from_catalog(preset_key),
            )
        else:
            if "params" in request.model_fields_set:
                params = normalize_model_params(dict(request.params) if request.params is not None else None)
            if "reasoning_config" in request.model_fields_set:
                reasoning_config = dict(request.reasoning_config) if request.reasoning_config is not None else None
                if isinstance(reasoning_config, dict):
                    reasoning_config = normalize_reasoning_config(reasoning_config)

        if profile.category == ModelProfileCategory.VISION:
            params = normalize_model_params(profile_for_catalog.params)

        updated = await self._profile_repo.update_profile(
            profile,
            name=request.name,
            model_id=request.model_id,
            params=params,
            reasoning_config=reasoning_config,
            catalog_model_key=catalog_model_key,
            source=profile_for_catalog.source if request.source is not None else None,
        )
        return self._profile_to_dto(updated)

    async def delete_profile(self, profile_id: int) -> None:
        await self._require_profile(profile_id)
        defaults = await self.get_defaults()
        if profile_id in {
            defaults.agent_profile_id,
            defaults.mini_agent_profile_id,
            defaults.embedding_profile_id,
            defaults.stt_profile_id,
            defaults.vision_profile_id,
        }:
            raise ValidationError("Cannot delete a profile that is configured as a tenant default")

        await self._profile_repo.delete_profile(self.tenant_id, profile_id)

    # ---------- Defaults ----------

    async def get_defaults(self) -> LLMDefaultsResponseDTO:
        defaults = await self._load_defaults()
        return LLMDefaultsResponseDTO(**defaults.to_dict())

    async def update_defaults(self, request: UpdateLLMDefaultsRequest) -> LLMDefaultsResponseDTO:
        current = await self._load_defaults()

        agent_profile_id = (
            request.agent_profile_id if request.agent_profile_id is not None else current.agent_profile_id
        )
        mini_profile_id = (
            request.mini_agent_profile_id
            if request.mini_agent_profile_id is not None
            else current.mini_agent_profile_id
        )
        embedding_profile_id = (
            request.embedding_profile_id if request.embedding_profile_id is not None else current.embedding_profile_id
        )
        stt_profile_id = (
            request.stt_profile_id if "stt_profile_id" in request.model_fields_set else current.stt_profile_id
        )
        vision_profile_id = (
            request.vision_profile_id if "vision_profile_id" in request.model_fields_set else current.vision_profile_id
        )

        await self._validate_default_profile(agent_profile_id, ModelProfileCategory.LLM)
        await self._validate_default_profile(mini_profile_id, ModelProfileCategory.LLM)
        await self._validate_default_profile(embedding_profile_id, ModelProfileCategory.EMBEDDING)
        if "stt_profile_id" in request.model_fields_set:
            await self._validate_default_profile(stt_profile_id, ModelProfileCategory.STT)
        if "vision_profile_id" in request.model_fields_set:
            await self._validate_default_profile(vision_profile_id, ModelProfileCategory.VISION)

        defaults = LLMDefaults(
            agent_profile_id=agent_profile_id,
            mini_agent_profile_id=mini_profile_id,
            embedding_profile_id=embedding_profile_id,
            stt_profile_id=stt_profile_id,
            vision_profile_id=vision_profile_id,
        )
        await self._save_defaults(defaults)
        return LLMDefaultsResponseDTO(**defaults.to_dict())

    # ---------- Runtime resolution (Phase 2 entry point) ----------

    async def validate_agent_model_profile(self, profile_id: int) -> None:
        """Ensure an agent-bound profile exists, is LLM-scoped, and provider is active."""
        try:
            await self.resolve_for_agent(profile_id)
        except ResourceNotFoundError as exc:
            raise ValidationError(str(exc)) from exc

    async def resolve_profile(self, profile_id: int) -> ResolvedModelConfig:
        profile = await self._require_profile(profile_id)
        provider = await self._require_provider(profile.provider_id)
        if not provider.is_active():
            raise ValidationError(f"LLM provider '{provider.display_name}' is disabled")

        _validate_media_profile(profile, provider)
        api_base = (provider.embedding_api_base or provider.api_base) if profile.is_embedding() else provider.api_base

        preset_key = provider.preset_key.strip() if provider.preset_key and provider.preset_key.strip() else None

        return ResolvedModelConfig(
            profile_id=profile.id,
            profile_name=profile.name,
            category=profile.category,
            model_id=profile.model_id,
            params=deepcopy(_public_params(profile)),
            provider_id=provider.id,
            provider_display_name=provider.display_name,
            provider_type=provider.type,
            provider_preset_key=preset_key,
            api_base=api_base,
            api_key=self._cipher.decrypt(provider.api_key_encrypted),
            catalog_model_key=profile.catalog_model_key,
            reasoning_config=deepcopy(profile.reasoning_config) if profile.reasoning_config else None,
            provider_config=deepcopy(provider.config) if provider.config else None,
        )

    async def get_profile_binding_timestamps(self, profile_id: int) -> tuple[datetime, datetime]:
        """Profile and provider ``updated_at`` for in-process LLM client cache keys.

        When either timestamp changes (e.g. provider API key update), callers should
        rebuild the bound chat model instead of reusing a cached client.
        """
        profile = await self._require_profile(profile_id)
        provider = await self._require_provider(profile.provider_id)
        return profile.updated_at, provider.updated_at

    async def resolve_default_llm_profile(self, *, mini: bool = False) -> ResolvedModelConfig:
        defaults = await self._load_defaults()
        profile_id = defaults.mini_agent_profile_id if mini else defaults.agent_profile_id
        if profile_id is None:
            role = "mini agent" if mini else "agent"
            raise ValidationError(f"Default {role} model profile is not configured")
        return await self.resolve_profile(profile_id)

    async def resolve_default_embedding_profile(self) -> ResolvedModelConfig:
        defaults = await self._load_defaults()
        if defaults.embedding_profile_id is None:
            raise ValidationError("Default embedding model profile is not configured")
        return await self.resolve_profile(defaults.embedding_profile_id)

    async def resolve_default_stt_profile(self) -> ResolvedModelConfig:
        defaults = await self._load_defaults()
        return await self._resolve_media_default(defaults.stt_profile_id, ModelProfileCategory.STT)

    async def resolve_default_vision_profile(self) -> ResolvedModelConfig:
        defaults = await self._load_defaults()
        return await self._resolve_media_default(defaults.vision_profile_id, ModelProfileCategory.VISION)

    async def _resolve_media_default(
        self, profile_id: int | None, category: ModelProfileCategory
    ) -> ResolvedModelConfig:
        if type(profile_id) is not int or profile_id <= 0:
            raise ValidationError(f"Default {category.value} model profile is not configured")
        resolved = await self.resolve_profile(profile_id)
        if resolved.category != category:
            raise ValidationError(f"Default {category.value} model profile has the wrong category")
        return resolved

    # ---------- Connection tests ----------

    async def test_profile_connection(self, profile_id: int, api_key: str = "") -> str:
        resolved = await self.resolve_profile(profile_id)
        if api_key:
            resolved = replace(resolved, api_key=api_key)
        return await self._test_resolved_connection(resolved)

    async def test_provider_connection(
        self,
        provider_id: int,
        *,
        api_base: str | None = None,
        model_id: str | None = None,
        api_key: str = "",
        category: ModelCategory = ModelCategory.LLM,
    ) -> str:
        """Test provider credentials using a linked profile or catalog preset model."""
        provider = await self._require_provider(provider_id)

        if model_id is None:
            profiles = await self._profile_repo.list_profiles(self.tenant_id)
            linked = [profile for profile in profiles if profile.provider_id == provider_id]
            matching = next((profile for profile in linked if profile.category.value == category.value), None)
            if matching is not None:
                return await self.test_profile_connection(matching.id, api_key)
            if category in (ModelCategory.LLM, ModelCategory.EMBEDDING):
                # Preserve the generic provider probe for existing chat/embedding clients.
                other = next((profile for profile in linked if profile.is_llm() or profile.is_embedding()), None)
                if other is not None:
                    return await self.test_profile_connection(other.id, api_key)
                if linked and category == ModelCategory.LLM:
                    # The generic "Test provider" action defaults to LLM even for a speech-only provider.
                    return await self.test_profile_connection(linked[0].id, api_key)

            if provider.preset_key:
                catalog_models = get_provider_catalog().list_models(category, provider=provider.preset_key)
                if catalog_models:
                    model_id = catalog_models[0]["model_id"]

        if model_id is None:
            raise ValidationError(
                "Cannot test connection: no model profile linked to this provider. Create a model profile first."
            )

        resolved_api_base = api_base or provider.api_base
        if category == ModelCategory.EMBEDDING:
            resolved_api_base = api_base or provider.embedding_api_base or provider.api_base

        key = api_key or self._cipher.decrypt(provider.api_key_encrypted)
        resolved = ResolvedModelConfig(
            profile_id=0,
            profile_name="catalog-test",
            category=ModelProfileCategory(category.value),
            model_id=model_id,
            params=None,
            provider_id=provider.id,
            provider_display_name=provider.display_name,
            provider_type=provider.type,
            provider_preset_key=provider.preset_key.strip() if provider.preset_key else None,
            api_base=resolved_api_base,
            api_key=key,
            provider_config=deepcopy(provider.config) if provider.config else None,
        )
        return await self._test_resolved_connection(resolved)

    async def test_connection(
        self,
        *,
        api_base: str,
        model_id: str,
        api_key: str,
        category: ModelCategory,
        provider_id: int | None = None,
    ) -> str:
        key = api_key
        provider_type = "openai-compatible"
        provider_display_name = "test"
        preset_key: str | None = None
        pid = 0
        if provider_id is not None:
            provider = await self._require_provider(provider_id)
            if not key:
                key = self._cipher.decrypt(provider.api_key_encrypted)
            provider_type = provider.type
            provider_display_name = provider.display_name
            preset_key = provider.preset_key.strip() if provider.preset_key else None
            pid = provider.id
        resolved = ResolvedModelConfig(
            profile_id=0,
            profile_name="test",
            category=ModelProfileCategory(category.value),
            model_id=model_id,
            params=None,
            provider_id=pid,
            provider_display_name=provider_display_name,
            provider_type=provider_type,
            provider_preset_key=preset_key,
            api_base=api_base,
            api_key=key,
        )
        return await self._test_resolved_connection(resolved)

    async def _test_resolved_connection(self, resolved: ResolvedModelConfig) -> str:
        """Probe the provider using the same resolved profile snapshot as agent runtime."""
        if not resolved.api_key:
            raise ValidationError("API key is required")
        if not resolved.api_base:
            raise ValidationError("API base URL is required")
        if not resolved.model_id:
            raise ValidationError("Model ID is required")

        try:
            if resolved.category == ModelProfileCategory.EMBEDDING:
                embeddings = create_embeddings(resolved)
                await embeddings.aembed_query("Hello, this is a connection test.")
            elif resolved.category == ModelProfileCategory.STT:
                profile = await self._media_outbound_profile(resolved.api_base)
                await transcribe_audio(resolved, _speech_test_sample(), "test.wav", "audio/wav", profile=profile)
            elif resolved.category == ModelProfileCategory.VISION:
                profile = await self._media_outbound_profile(resolved.api_base)
                await probe_vision_input(
                    api_base=resolved.api_base,
                    api_key=resolved.api_key,
                    model_id=resolved.model_id,
                    profile=profile,
                )
            else:
                llm = create_chat_model(resolved)
                await llm.ainvoke("Hello, this is a connection test. Please respond with 'OK'.")
        except ValidationError:
            raise
        except Exception as exc:
            if resolved.category in _MEDIA_CATEGORIES:
                logger.warning(
                    "Media connection test failed tenant=%s error_type=%s", self.tenant_id, type(exc).__name__
                )
                raise ValidationError("Connection test failed. Check the model, endpoint and credentials.") from None
            logger.error("Connection test failed for tenant %s: %s", self.tenant_id, exc, exc_info=True)
            raise ValidationError(f"Connection test failed: {exc}") from exc

        return "Connection test passed"

    # ---------- Internal helpers ----------

    async def _require_provider(self, provider_id: int, *, for_update: bool = False) -> LLMProviderDomain:
        provider = await self._provider_repo.get_provider(self.tenant_id, provider_id, for_update=for_update)
        if provider is None:
            raise ResourceNotFoundError(f"LLM provider {provider_id} not found")
        return provider

    async def _require_profile(self, profile_id: int) -> LLMModelProfileDomain:
        profile = await self._profile_repo.get_profile(self.tenant_id, profile_id)
        if profile is None:
            raise ResourceNotFoundError(f"LLM model profile {profile_id} not found")
        return profile

    async def _validate_default_profile(
        self,
        profile_id: int | None,
        expected_category: ModelProfileCategory,
    ) -> None:
        if profile_id is None:
            return
        profile = await self._require_profile(profile_id)
        if profile.category != expected_category:
            raise ValidationError(
                f"Profile {profile_id} has category '{profile.category.value}', expected '{expected_category.value}'"
            )
        if expected_category in _MEDIA_CATEGORIES:
            provider = await self._require_provider(profile.provider_id)
            if not provider.is_active():
                raise ValidationError("Cannot select a model from a disabled provider")
            _validate_media_profile(profile, provider)

    async def _get_tenant_row(self) -> Tenant:
        result = await self.db.execute(select(Tenant).where(Tenant.id == self.tenant_id))
        tenant = result.scalar_one_or_none()
        if tenant is None:
            raise ResourceNotFoundError(f"Tenant {self.tenant_id} not found")
        return tenant

    async def _get_tenant_config(self) -> dict[str, Any]:
        tenant = await self._get_tenant_row()
        return tenant.config or {}

    async def tenant_egress_config(self) -> TenantEgressConfig:
        return tenant_egress_from_config(await self._get_tenant_config())

    async def _media_outbound_profile(self, api_base: str) -> OutboundHttpProfile:
        return await prepare_media_outbound_profile(api_base, await self.tenant_egress_config())

    async def _load_defaults(self) -> LLMDefaults:
        tenant_config = await self._get_tenant_config()
        return LLMDefaults.from_dict(tenant_config.get("llm_defaults"))

    async def _save_defaults(self, defaults: LLMDefaults) -> None:
        tenant = await self._get_tenant_row()
        existing_config = tenant.config or {}
        tenant.config = {**existing_config, "llm_defaults": defaults.to_dict()}
        flag_modified(tenant, "config")
        await self.db.flush()

    def _provider_to_dto(self, provider: LLMProviderDomain) -> LLMProviderResponseDTO:
        decrypted = self._cipher.decrypt(provider.api_key_encrypted)
        return LLMProviderResponseDTO(
            id=provider.id,
            display_name=provider.display_name,
            preset_key=provider.preset_key,
            type=provider.type,
            api_base=provider.api_base,
            embedding_api_base=provider.embedding_api_base,
            api_key_masked=mask_secret_for_display(decrypted),
            status=provider.status,
        )

    def _profile_to_dto(self, profile: LLMModelProfileDomain) -> LLMModelProfileResponseDTO:
        return LLMModelProfileResponseDTO(
            id=profile.id,
            provider_id=profile.provider_id,
            name=profile.name,
            category=profile.category,
            model_id=profile.model_id,
            params=_public_params(profile),
            reasoning_config=profile.reasoning_config,
            catalog_model_key=profile.catalog_model_key,
            source=profile.source.value,
        )
