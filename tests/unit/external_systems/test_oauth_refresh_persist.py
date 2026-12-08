"""OAuth refresh rejection must commit expired status outside the caller's session."""

from __future__ import annotations

from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

from apps.shared.common.exceptions import IntegrationNotConnectedError, ValidationError
from apps.shared.external_systems.credentials.domain import CREDENTIAL_STATUS_ACTIVE, CREDENTIAL_STATUS_EXPIRED
from apps.shared.external_systems.credentials.repository import UserIntegrationCredentialRepository
from apps.shared.external_systems.credentials.user_secrets_policy import prepare_user_binding_secrets_for_storage
from apps.shared.external_systems.oauth.refresh import maybe_refresh_oauth2_secrets
from apps.shared.infra.crypto.field_cipher import FieldCipher
from apps.shared.infra.db.models import Base, Tenant, User, UserIntegrationCredential
from apps.shared.infra.oauth import OAuth2TokenClient


@pytest.mark.asyncio
async def test_permanent_refresh_rejected_survives_outer_session_rollback(monkeypatch):
    from sqlalchemy.ext.asyncio import async_sessionmaker as _asm

    cipher = FieldCipher(f"synthetic-oauth-persist-{uuid4().hex[:12]}")
    engine = create_async_engine("sqlite+aiosqlite:///:memory:", future=True)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    session_factory = _asm(engine, class_=AsyncSession, expire_on_commit=False, future=True)

    @asynccontextmanager
    async def committed_app_db_session():
        async with session_factory() as session:
            try:
                yield session
                await session.commit()
            except Exception:
                await session.rollback()
                raise

    monkeypatch.setattr(
        "apps.shared.infra.db.session.app_db_session",
        committed_app_db_session,
    )

    resource_id = 901
    async with session_factory() as seed:
        suffix = uuid4().hex[:8]
        tenant = Tenant(name=f"t_{suffix}", slug=f"t-{suffix}", config=None)
        seed.add(tenant)
        await seed.flush()
        user = User(
            username=f"u_{suffix}",
            email=f"{suffix}@test.local",
            hashed_password="x",
            tenant_id=tenant.id,
            role="member",
        )
        seed.add(user)
        await seed.flush()
        secrets_enc = prepare_user_binding_secrets_for_storage(
            {"access_token": "stale", "refresh_token": "bad-refresh"},
            cipher=cipher,
        )
        seed.add(
            UserIntegrationCredential(
                tenant_id=tenant.id,
                user_id=user.id,
                resource_type="data_source",
                resource_id=resource_id,
                auth_type="oauth2",
                secrets_enc=secrets_enc,
                status=CREDENTIAL_STATUS_ACTIVE,
                expires_at=datetime.now(UTC) - timedelta(hours=1),
            )
        )
        await seed.commit()
        tenant_id = tenant.id
        user_id = user.id

    async def fake_refresh(self, *, config, refresh_token):
        raise ValidationError(
            "OAuth token endpoint returned HTTP 400 (invalid_grant)",
            {
                "oauth_error": "invalid_grant",
                "oauth_token_failure_kind": "token_endpoint_error",
                "http_status": 400,
            },
        )

    monkeypatch.setattr(OAuth2TokenClient, "refresh", fake_refresh)

    async with session_factory() as outer:
        repo = UserIntegrationCredentialRepository(outer)
        binding = await repo.get_binding(
            tenant_id=tenant_id,
            user_id=user_id,
            resource_type="data_source",
            resource_id=resource_id,
        )
        assert binding is not None
        user_secrets = cipher.decrypt_dict(
            binding.secrets_enc,
            sensitive_fields={"access_token", "refresh_token"},
        )
        with pytest.raises(IntegrationNotConnectedError):
            await maybe_refresh_oauth2_secrets(
                auth_type="oauth2",
                oauth_template={
                    "client_id": "synthetic-client",
                    "token_url": "https://auth.example.test/token",
                },
                user_secrets=user_secrets,
                expires_at=binding.expires_at,
                resource_type="data_source",
                resource_id=resource_id,
                binding=binding,
                cipher=cipher,
            )
        await outer.rollback()

    async with session_factory() as verify:
        repo = UserIntegrationCredentialRepository(verify)
        fresh = await repo.get_binding(
            tenant_id=tenant_id,
            user_id=user_id,
            resource_type="data_source",
            resource_id=resource_id,
        )
        assert fresh is not None
        assert fresh.status == CREDENTIAL_STATUS_EXPIRED
        decrypted = cipher.decrypt_dict(
            fresh.secrets_enc,
            sensitive_fields={"access_token", "refresh_token"},
        )
        assert "refresh_token" not in decrypted

    await engine.dispose()
