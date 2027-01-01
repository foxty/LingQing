"""Multi-session create/update for profiles that need an out-of-band media capability check."""

from apps.shared.infra.db import session
from apps.shared.llm_providers.dtos import (
    CreateLLMModelProfileRequest,
    LLMModelProfileResponseDTO,
    UpdateLLMModelProfileRequest,
)
from apps.shared.llm_providers.service import LLMProviderConfigService


async def save_profile(
    tenant_id: int,
    request: CreateLLMModelProfileRequest | UpdateLLMModelProfileRequest,
    *,
    profile_id: int | None = None,
) -> LLMModelProfileResponseDTO:
    async def save(service: LLMProviderConfigService, binding: str | None = None) -> LLMModelProfileResponseDTO:
        if isinstance(request, CreateLLMModelProfileRequest):
            return await service.create_profile(request, verified_binding=binding)
        assert profile_id is not None
        return await service.update_profile(profile_id, request, verified_binding=binding)

    async with session.app_db_session() as db:
        service = LLMProviderConfigService(tenant_id, db)
        capability_check = await service.prepare_capability_check(request, profile_id=profile_id)
        if capability_check is None:
            return await save(service)

    verified = await capability_check.verify()
    binding = verified if isinstance(verified, str) else None
    async with session.app_db_session() as db:
        return await save(LLMProviderConfigService(tenant_id, db), binding)
