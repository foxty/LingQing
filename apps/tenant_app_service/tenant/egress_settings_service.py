"""Tenant egress allowlist settings (API connector internal mode)."""

from __future__ import annotations

from sqlalchemy.ext.asyncio import AsyncSession

from apps.config import EnvConfig
from apps.shared.common.exceptions import ResourceNotFoundError, ValidationError
from apps.shared.infra.logging import get_logger
from apps.shared.tenant.egress_policy import (
    TenantEgressConfig,
    merge_unique_egress_domains,
    normalize_egress_domain_entry,
    tenant_egress_from_config,
)
from apps.tenant_app_service.tenant.repository import TenantRepository
from apps.tenant_app_service.tenant.schemas import TenantEgressSettingsDTO, UpdateTenantEgressSettingsRequest

logger = get_logger(__name__)


class TenantEgressSettingsService:
    def __init__(self, db: AsyncSession):
        self.db = db
        self.tenant_repo = TenantRepository(db)

    @staticmethod
    def _to_dto(config: TenantEgressConfig) -> TenantEgressSettingsDTO:
        return TenantEgressSettingsDTO(
            internal_connectors_enabled=config.internal_connectors_enabled,
            allowed_destination_domains=list(config.allowed_destination_domains),
        )

    async def get_for_tenant(self, tenant_id: int) -> TenantEgressSettingsDTO:
        tenant = await self.tenant_repo.get_by_id(tenant_id)
        if not tenant:
            raise ResourceNotFoundError("Tenant not found", {"tenant_id": tenant_id})
        return self._to_dto(tenant_egress_from_config(tenant.config if isinstance(tenant.config, dict) else None))

    async def update_for_tenant(
        self,
        tenant_id: int,
        request: UpdateTenantEgressSettingsRequest,
    ) -> TenantEgressSettingsDTO:
        tenant = await self.tenant_repo.get_by_id(tenant_id)
        if not tenant:
            raise ResourceNotFoundError("Tenant not found", {"tenant_id": tenant_id})

        current = tenant_egress_from_config(tenant.config if isinstance(tenant.config, dict) else None)
        updates = request.model_dump(exclude_unset=True)

        enabled = current.internal_connectors_enabled
        if "internal_connectors_enabled" in updates:
            enabled = bool(updates["internal_connectors_enabled"])

        domains = list(current.allowed_destination_domains)
        if "allowed_destination_domains" in updates:
            raw_domains = updates["allowed_destination_domains"]
            if raw_domains is None:
                domains = []
            else:
                if not isinstance(raw_domains, list):
                    raise ValidationError("allowed_destination_domains must be a list")
                if len(raw_domains) > EnvConfig.TENANT_EGRESS_MAX_DOMAINS:
                    raise ValidationError(
                        f"At most {EnvConfig.TENANT_EGRESS_MAX_DOMAINS} egress domains are allowed per tenant"
                    )
                domains = [normalize_egress_domain_entry(str(item)) for item in raw_domains]
                domains = list(merge_unique_egress_domains((), domains))

        next_config = TenantEgressConfig(
            internal_connectors_enabled=enabled,
            allowed_destination_domains=tuple(domains),
        )
        merged_root = dict(tenant.config) if isinstance(tenant.config, dict) else {}
        merged_root["egress"] = {
            "internal_connectors_enabled": next_config.internal_connectors_enabled,
            "allowed_destination_domains": list(next_config.allowed_destination_domains),
        }
        await self.tenant_repo.update_tenant(tenant_id, config=merged_root)
        logger.info("Updated tenant egress settings for tenant %s", tenant_id)
        return self._to_dto(next_config)
