"""Resource-agnostic OAuth 2.0 user token refresh policy."""

from __future__ import annotations

from collections.abc import Mapping
from datetime import UTC, datetime, timedelta
from enum import StrEnum
from typing import TYPE_CHECKING, Any

from apps.shared.common.exceptions import IntegrationNotConnectedError, ValidationError
from apps.shared.external_systems.credentials.domain import AUTH_TYPE_OAUTH2, CREDENTIAL_STATUS_EXPIRED
from apps.shared.external_systems.credentials.integration_codes import (
    INTEGRATION_CREDENTIAL_EXPIRED,
    INTEGRATION_OAUTH_CONFIG_INVALID,
    INTEGRATION_RECONNECT_REQUIRED,
)
from apps.shared.external_systems.credentials.user_secrets_policy import (
    prepare_user_binding_secrets_for_storage,
)
from apps.shared.infra.crypto.field_cipher import FieldCipher
from apps.shared.infra.oauth import (
    OAuth2TokenClient,
    OAuthTokenClientConfig,
    OAuthTokenSet,
)

if TYPE_CHECKING:
    from apps.shared.infra.db.models import UserIntegrationCredential

REFRESH_LEEWAY_SECONDS = 60

# RFC 6749 token-endpoint ``error`` values that mean the user's refresh grant is dead.
OAUTH_REFRESH_RECONNECT_ERRORS: frozenset[str] = frozenset({"invalid_grant"})


class OAuthRefreshFailureKind(StrEnum):
    PERMANENT = "permanent"
    TRANSIENT = "transient"


def classify_oauth_refresh_validation_error(exc: ValidationError) -> OAuthRefreshFailureKind:
    """Classify refresh failures using structured ``ValidationError.details`` from the token client."""
    details = exc.details or {}
    if details.get("oauth_token_failure_kind") == "transport":
        return OAuthRefreshFailureKind.TRANSIENT

    http_status = details.get("http_status")
    if isinstance(http_status, int) and http_status >= 500:
        return OAuthRefreshFailureKind.TRANSIENT

    oauth_error = details.get("oauth_error")
    if isinstance(oauth_error, str) and oauth_error.strip().lower() in OAUTH_REFRESH_RECONNECT_ERRORS:
        return OAuthRefreshFailureKind.PERMANENT

    return OAuthRefreshFailureKind.TRANSIENT


def _strip_refresh_token(user_secrets: dict[str, Any]) -> dict[str, Any]:
    stripped = {**user_secrets}
    stripped.pop("refresh_token", None)
    return stripped


def _integration_error_details(*, resource_type: str, resource_id: int | None) -> dict[str, Any]:
    details: dict[str, Any] = {"resource_type": resource_type}
    if resource_id is not None:
        details["resource_id"] = resource_id
    return details


async def _commit_binding_refresh_rejected(
    *,
    tenant_id: int,
    user_id: int,
    resource_type: str,
    resource_id: int,
    user_secrets: dict[str, Any],
    cipher: FieldCipher,
) -> None:
    """Persist ``expired`` in a committed session (survives outer rollback on agent tools)."""
    from apps.shared.external_systems.credentials.repository import UserIntegrationCredentialRepository
    from apps.shared.infra.db.session import app_db_session

    stripped = _strip_refresh_token(user_secrets)
    secrets_enc = prepare_user_binding_secrets_for_storage(stripped, cipher=cipher)
    now = datetime.now(UTC)

    async with app_db_session() as db:
        repo = UserIntegrationCredentialRepository(db)
        row = await repo.get_binding(
            tenant_id=tenant_id,
            user_id=user_id,
            resource_type=resource_type,
            resource_id=resource_id,
        )
        if row is None or row.status == CREDENTIAL_STATUS_EXPIRED:
            return
        row.status = CREDENTIAL_STATUS_EXPIRED
        row.secrets_enc = secrets_enc
        row.updated_at = now
        await db.flush()


async def _persist_binding_refresh_rejected(
    *,
    binding: UserIntegrationCredential,
    user_secrets: dict[str, Any],
    cipher: FieldCipher,
) -> None:
    await _commit_binding_refresh_rejected(
        tenant_id=binding.tenant_id,
        user_id=binding.user_id,
        resource_type=binding.resource_type,
        resource_id=binding.resource_id,
        user_secrets=user_secrets,
        cipher=cipher,
    )
    secrets_enc = prepare_user_binding_secrets_for_storage(_strip_refresh_token(user_secrets), cipher=cipher)
    binding.status = CREDENTIAL_STATUS_EXPIRED
    binding.secrets_enc = secrets_enc
    binding.updated_at = datetime.now(UTC)


def is_oauth_refresh_due(expires_at: datetime | None) -> bool:
    if expires_at is None:
        return False
    normalized = expires_at.replace(tzinfo=UTC) if expires_at.tzinfo is None else expires_at.astimezone(UTC)
    return normalized <= datetime.now(UTC) + timedelta(seconds=REFRESH_LEEWAY_SECONDS)


async def maybe_refresh_oauth2_secrets(
    *,
    auth_type: str | None,
    oauth_template: Mapping[str, Any],
    user_secrets: dict[str, Any],
    expires_at: datetime | None,
    resource_type: str,
    resource_id: int | None = None,
    token_client: OAuth2TokenClient | None = None,
    binding: UserIntegrationCredential | None = None,
    cipher: FieldCipher | None = None,
) -> OAuthTokenSet | None:
    """Refresh user OAuth2 tokens when near/past expiry; return ``None`` when still fresh."""
    if not is_oauth_refresh_due(expires_at):
        return None

    resource_details = _integration_error_details(resource_type=resource_type, resource_id=resource_id)

    refresh_token = user_secrets.get("refresh_token")
    if auth_type != AUTH_TYPE_OAUTH2 or not isinstance(refresh_token, str) or not refresh_token.strip():
        raise IntegrationNotConnectedError(
            "Integration credentials expired; reconnect to continue",
            {**resource_details, "code": INTEGRATION_CREDENTIAL_EXPIRED},
        )

    try:
        # Endpoint and client configuration is administrator-controlled. Never
        # allow user credential payloads to override where shared secrets are sent.
        endpoint_config = OAuthTokenClientConfig.from_mapping(oauth_template)
    except ValidationError as exc:
        raise IntegrationNotConnectedError(
            "Invalid OAuth2 integration configuration",
            {**resource_details, "code": INTEGRATION_OAUTH_CONFIG_INVALID},
        ) from exc

    client = token_client or OAuth2TokenClient()
    try:
        return await client.refresh(
            config=endpoint_config,
            refresh_token=refresh_token,
        )
    except ValidationError as exc:
        if classify_oauth_refresh_validation_error(exc) != OAuthRefreshFailureKind.PERMANENT:
            raise
        if binding is not None and cipher is not None:
            await _persist_binding_refresh_rejected(
                binding=binding,
                user_secrets=user_secrets,
                cipher=cipher,
            )
        raise IntegrationNotConnectedError(
            "Integration credentials expired; reconnect to continue",
            {
                **resource_details,
                "code": INTEGRATION_RECONNECT_REQUIRED,
                "reason": "oauth_refresh_rejected",
            },
        ) from exc
