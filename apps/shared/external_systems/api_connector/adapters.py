"""Mapping adapters for API connector layers."""

from __future__ import annotations

import dataclasses
from dataclasses import replace
from datetime import UTC, datetime
from typing import Any

from pydantic import BaseModel

from apps.shared.external_systems.api_connector.auth_config_secrets_policy import (
    decrypt_auth_config_from_storage,
    redact_auth_config_for_api,
)
from apps.shared.external_systems.api_connector.constants import (
    AUTH_TYPE_API_KEY,
    AUTH_TYPE_BASIC,
    AUTH_TYPE_BEARER,
    AUTH_TYPE_CUSTOM,
    AUTH_TYPE_OAUTH2,
    CONNECTOR_STATUS_ACTIVE,
    OPERATION_SOURCE_MANUAL,
    OPERATION_STATUS_ACTIVE,
    TOKEN_AUTH_METHOD_CLIENT_SECRET_BASIC,
    TOKEN_AUTH_METHOD_CLIENT_SECRET_POST,
)
from apps.shared.external_systems.api_connector.domain import (
    ApiConnectorCredentialSubject,
    ApiConnectorDomain,
    ApiKeyAuthConfig,
    ApiOperationDomain,
    BasicAuthConfig,
    BearerAuthConfig,
    CustomAuthConfig,
    ExecutionRulesDomain,
    NoAuthConfig,
    OAuth2AuthConfig,
    RatePolicyDomain,
)
from apps.shared.external_systems.api_connector.schema_parser import OperationSpec
from apps.shared.external_systems.api_connector.schemas import (
    ApiConnectorResponse,
    ApiExecutionRulesSchema,
    ApiOperationResponse,
    ApiRatePolicySchema,
)
from apps.shared.external_systems.domain.types import effective_credential_mode
from apps.shared.infra.crypto.field_cipher import FieldCipher
from apps.shared.infra.db.models import ApiConnector, ApiOperationIndex


def auth_config_to_dict(auth_config: Any) -> dict[str, Any]:
    """Normalize request/domain auth_config to a JSON-serializable dict."""
    if not auth_config:
        return {}
    if isinstance(auth_config, dict):
        return auth_config
    if isinstance(auth_config, BaseModel):
        return auth_config.model_dump()
    if dataclasses.is_dataclass(auth_config) and not isinstance(auth_config, type):
        return dataclasses.asdict(auth_config)
    raise TypeError(f"Unsupported auth_config type: {type(auth_config).__name__}")


def dict_to_auth_config(auth_type: str, auth_dict: dict[str, Any]):
    """Convert raw dict to typed domain auth config dataclass.

    Args:
        auth_type: The auth type string (api_key, bearer, basic, custom, none)
        auth_dict: Decrypted auth config dict from database

    Returns:
        Typed AuthConfig dataclass instance
    """
    if not auth_dict:
        return NoAuthConfig()

    if auth_type == AUTH_TYPE_API_KEY:
        return ApiKeyAuthConfig(
            key_name=auth_dict.get("key_name", "X-API-Key"),
            key_value=auth_dict.get("key_value"),
            api_key=auth_dict.get("api_key"),
        )
    if auth_type == AUTH_TYPE_BEARER:
        return BearerAuthConfig(
            token=auth_dict.get("token"),
            access_token=auth_dict.get("access_token"),
        )
    if auth_type == AUTH_TYPE_BASIC:
        return BasicAuthConfig(
            username=auth_dict.get("username"),
            password=auth_dict.get("password"),
        )
    if auth_type == AUTH_TYPE_CUSTOM:
        return CustomAuthConfig(
            login_endpoint=auth_dict.get("login_endpoint", ""),
            login_method=auth_dict.get("login_method", "POST"),
            login_payload_template=auth_dict.get("login_payload_template", {}),
            token_extraction=auth_dict.get("token_extraction", {}),
            request_headers=auth_dict.get("request_headers", {}),
            extra_config=auth_dict.get("extra_config", {}),
        )
    if auth_type == AUTH_TYPE_OAUTH2:
        token_auth_method = auth_dict.get("token_auth_method", TOKEN_AUTH_METHOD_CLIENT_SECRET_POST)
        if token_auth_method not in {
            TOKEN_AUTH_METHOD_CLIENT_SECRET_POST,
            TOKEN_AUTH_METHOD_CLIENT_SECRET_BASIC,
        }:
            token_auth_method = TOKEN_AUTH_METHOD_CLIENT_SECRET_POST
        return OAuth2AuthConfig(
            authorize_url=auth_dict.get("authorize_url", ""),
            token_url=auth_dict.get("token_url", ""),
            client_id=auth_dict.get("client_id", ""),
            client_secret=auth_dict.get("client_secret"),
            scopes=list(auth_dict.get("scopes") or []),
            scope_param=auth_dict.get("scope_param", "scope"),
            redirect_uri=auth_dict.get("redirect_uri"),
            token_auth_method=token_auth_method,
            token_response_path=auth_dict.get("token_response_path"),
            extra_authorize_params=dict(auth_dict.get("extra_authorize_params") or {}),
            pkce_exempt_hosts=list(auth_dict.get("pkce_exempt_hosts") or []),
            pkce_exempt_path=auth_dict.get("pkce_exempt_path"),
            token_minimal_body_hosts=list(auth_dict.get("token_minimal_body_hosts") or []),
            token_minimal_body_path=auth_dict.get("token_minimal_body_path"),
            access_token=auth_dict.get("access_token"),
            refresh_token=auth_dict.get("refresh_token"),
            token_type=auth_dict.get("token_type", "Bearer"),
            expires_at=auth_dict.get("expires_at"),
        )
    return NoAuthConfig()


def connector_entity_to_domain(
    connector: ApiConnector,
    cipher: FieldCipher | None = None,
    *,
    auth_dict: dict[str, Any] | None = None,
) -> ApiConnectorDomain:
    """Convert DB entity to domain model.

    Args:
        connector: DB entity
        cipher: Decrypt ``auth_config`` from the row when ``auth_dict`` is not supplied (admin/CRUD paths).
        auth_dict: Pre-resolved plaintext auth (runtime execution — shared or per-user via resolver).
    """
    owner_name = (
        connector.owner_user.username
        if connector.owner_user
        else "已删除用户"
        if connector.owner_id is not None
        else None
    )

    if auth_dict is not None:
        decrypted_dict = auth_dict
    else:
        raw_auth_config = connector.auth_config or {}
        if cipher and raw_auth_config:
            decrypted_dict = decrypt_auth_config_from_storage(raw_auth_config, cipher=cipher)
        else:
            decrypted_dict = raw_auth_config

    auth_config = dict_to_auth_config(connector.auth_type, decrypted_dict)

    return ApiConnectorDomain(
        id=connector.id,
        tenant_id=connector.tenant_id,
        owner_id=connector.owner_id,
        owner_name=owner_name,
        name=connector.name,
        description=connector.description,
        base_url=connector.base_url,
        allow_internal_traffic=bool(connector.allow_internal_traffic),
        auth_type=connector.auth_type,
        auth_config=auth_config,
        rate_policy=RatePolicyDomain.from_raw(connector.rate_policy),
        schema_source_type=connector.schema_source_type,
        schema_source_url=connector.schema_source_url,
        schema_metadata=connector.schema_metadata or {},
        schema_last_synced_at=connector.schema_last_synced_at,
        status=connector.status,
        credential_mode=effective_credential_mode(connector.credential_mode),
        pack_ref=connector.pack_ref,
        installed_pack_version=connector.installed_pack_version,
        agent_instructions=connector.agent_instructions,
        execution_rules=ExecutionRulesDomain.from_raw(connector.execution_rules),
        created_at=connector.created_at,
        updated_at=connector.updated_at,
    )


def connector_entity_to_credential_subject(connector: ApiConnector) -> ApiConnectorCredentialSubject:
    return ApiConnectorCredentialSubject(
        id=connector.id,
        tenant_id=connector.tenant_id,
        auth_type=connector.auth_type,
        credential_mode=effective_credential_mode(connector.credential_mode),
        auth_config_encrypted=connector.auth_config or {},
    )


def connector_domain_with_resolved_auth(
    connector: ApiConnectorDomain,
    auth_dict: dict[str, Any],
) -> ApiConnectorDomain:
    return replace(connector, auth_config=dict_to_auth_config(connector.auth_type, auth_dict))


def new_connector_entity_from_create(
    *,
    tenant_id: int,
    owner_id: int,
    name: str,
    description: str | None,
    base_url: str,
    auth_type: str,
    auth_config_encrypted: dict[str, Any],
    rate_policy: dict[str, Any],
    schema_source_type: str,
    schema_source_url: str | None,
    credential_mode: str,
    pack_ref: str | None,
    installed_pack_version: str | None,
    agent_instructions: str | None,
    execution_rules: dict[str, Any],
    allow_internal_traffic: bool,
) -> ApiConnector:
    return ApiConnector(
        tenant_id=tenant_id,
        owner_id=owner_id,
        name=name,
        description=description,
        base_url=base_url,
        allow_internal_traffic=allow_internal_traffic,
        auth_type=auth_type,
        auth_config=auth_config_encrypted,
        rate_policy=rate_policy,
        schema_source_type=schema_source_type,
        schema_source_url=schema_source_url,
        status=CONNECTOR_STATUS_ACTIVE,
        credential_mode=credential_mode,
        pack_ref=pack_ref,
        installed_pack_version=installed_pack_version,
        agent_instructions=agent_instructions,
        execution_rules=execution_rules,
    )


def imported_operation_domain_from_spec(
    *,
    connector_id: int,
    owner_id: int,
    spec: OperationSpec,
) -> ApiOperationDomain:
    return ApiOperationDomain.draft_imported_from_fields(
        connector_id=connector_id,
        owner_id=owner_id,
        method=spec.method,
        path_template=spec.path_template,
        operation_id=spec.operation_id,
        summary=spec.summary,
        description=spec.description,
        tags=spec.tags,
        request_schema=spec.request_schema,
        response_schema=spec.response_schema,
        auth_requirement=spec.auth_requirement,
    )


def manual_operation_domain_from_values(
    *,
    connector_id: int,
    owner_id: int,
    method: str,
    path_template: str,
    operation_id: str | None,
    summary: str,
    description: str | None,
    tags: list[str],
    request_schema: dict[str, Any],
    response_schema: dict[str, Any],
    auth_requirement: str,
    risk_level: str,
) -> ApiOperationDomain:
    now = datetime.now(UTC)
    seed = f"{method}:{path_template}:{operation_id or ''}"
    operation_uid = ApiOperationDomain.build_operation_uid(
        connector_id=connector_id,
        seed=seed,
        source=OPERATION_SOURCE_MANUAL,
    )
    domain = ApiOperationDomain(
        id=0,
        connector_id=connector_id,
        operation_uid=operation_uid,
        method=method,
        path_template=path_template,
        operation_id=operation_id,
        summary=summary,
        description=description,
        tags=tags,
        request_schema=request_schema,
        response_schema=response_schema,
        auth_requirement=auth_requirement,
        risk_level=risk_level,
        source=OPERATION_SOURCE_MANUAL,
        upstream_key=None,
        content_hash=None,
        status=OPERATION_STATUS_ACTIVE,
        owner_id=owner_id,
        created_at=now,
        updated_at=now,
    )
    return replace(domain, content_hash=domain.spec_content_hash())


def operation_entity_to_domain(
    operation: ApiOperationIndex,
    resource_index: Any | None = None,
) -> ApiOperationDomain:
    return ApiOperationDomain(
        id=operation.id,
        connector_id=operation.connector_id,
        operation_uid=operation.operation_uid,
        method=operation.method,
        path_template=operation.path_template,
        operation_id=operation.operation_id,
        summary=operation.summary,
        description=operation.description,
        tags=operation.tags or [],
        request_schema=operation.request_schema,
        response_schema=operation.response_schema,
        auth_requirement=operation.auth_requirement,
        risk_level=operation.risk_level,
        source=operation.source,
        upstream_key=operation.upstream_key,
        content_hash=operation.content_hash,
        status=operation.status,
        owner_id=operation.owner_id,
        created_at=operation.created_at,
        updated_at=operation.updated_at,
        last_vector_synced_at=resource_index.vector_synced_at if resource_index else None,
        last_vector_sync_error=resource_index.vector_sync_error if resource_index else None,
        last_vector_sync_failed_at=resource_index.vector_sync_error_at if resource_index else None,
    )


def connector_domain_to_response(connector: ApiConnectorDomain) -> ApiConnectorResponse:
    """Convert domain model to response DTO with masked auth_config.

    The auth_config in the domain model is a typed dataclass (already decrypted).
    This function converts it to dict and masks sensitive fields before creating the response DTO.

    Args:
        connector: Domain model with decrypted auth_config dataclass

    Returns:
        Response DTO with masked auth_config
    """
    auth_config_dict = auth_config_to_dict(connector.auth_config)

    masked_auth_config, masked_fields = redact_auth_config_for_api(auth_config_dict)

    return ApiConnectorResponse(
        id=connector.id,
        tenant_id=connector.tenant_id,
        owner_id=connector.owner_id,
        owner_name=connector.owner_name,
        name=connector.name,
        description=connector.description,
        base_url=connector.base_url,
        allow_internal_traffic=bool(connector.allow_internal_traffic),
        auth_type=connector.auth_type,
        auth_config=masked_auth_config,
        rate_policy=ApiRatePolicySchema.from_domain(connector.rate_policy),
        execution_rules=ApiExecutionRulesSchema(**connector.execution_rules.to_dict()),
        pack_ref=connector.pack_ref,
        installed_pack_version=connector.installed_pack_version,
        agent_instructions=connector.agent_instructions,
        schema_source_type=connector.schema_source_type,
        schema_source_url=connector.schema_source_url,
        schema_metadata=connector.schema_metadata,
        schema_last_synced_at=connector.schema_last_synced_at,
        status=connector.status,
        credential_mode=effective_credential_mode(connector.credential_mode),
        user_connection_status=None,
        masked_fields=masked_fields,
        created_at=connector.created_at,
        updated_at=connector.updated_at,
    )


def operation_domain_to_new_entity(domain: ApiOperationDomain, *, tenant_id: int) -> ApiOperationIndex:
    """Map domain to a new ORM row (insert). Persistence boundary only."""
    return ApiOperationIndex(
        tenant_id=tenant_id,
        connector_id=domain.connector_id,
        owner_id=domain.owner_id,
        operation_uid=domain.operation_uid,
        method=domain.method,
        path_template=domain.path_template,
        operation_id=domain.operation_id,
        summary=domain.summary,
        description=domain.description,
        tags=domain.tags,
        request_schema=domain.request_schema,
        response_schema=domain.response_schema,
        auth_requirement=domain.auth_requirement,
        risk_level=domain.risk_level,
        source=domain.source,
        upstream_key=domain.upstream_key,
        content_hash=domain.content_hash,
        status=domain.status,
    )


def apply_operation_domain_to_entity(entity: ApiOperationIndex, domain: ApiOperationDomain) -> None:
    """Copy mutable operation fields from domain onto an existing ORM row."""
    entity.method = domain.method
    entity.path_template = domain.path_template
    entity.operation_uid = domain.operation_uid
    entity.operation_id = domain.operation_id
    entity.summary = domain.summary
    entity.description = domain.description
    entity.tags = domain.tags
    entity.request_schema = domain.request_schema
    entity.response_schema = domain.response_schema
    entity.upstream_key = domain.upstream_key
    entity.content_hash = domain.content_hash
    entity.status = domain.status
    entity.updated_at = domain.updated_at


def apply_connector_pack_metadata_to_entity(entity: ApiConnector, domain: ApiConnectorDomain) -> None:
    """Persist pack-driven connector metadata fields from domain."""
    entity.agent_instructions = domain.agent_instructions
    entity.execution_rules = domain.execution_rules.to_dict()
    entity.installed_pack_version = domain.installed_pack_version
    entity.updated_at = domain.updated_at


def operation_domain_to_response(operation: ApiOperationDomain) -> ApiOperationResponse:
    return ApiOperationResponse(
        id=operation.id,
        connector_id=operation.connector_id,
        operation_uid=operation.operation_uid,
        method=operation.method,
        path_template=operation.path_template,
        operation_id=operation.operation_id,
        summary=operation.summary,
        description=operation.description,
        tags=operation.tags,
        request_schema=operation.request_schema,
        response_schema=operation.response_schema,
        auth_requirement=operation.auth_requirement,
        risk_level=operation.risk_level,
        source=operation.source,
        upstream_key=operation.upstream_key,
        status=operation.status,
        owner_id=operation.owner_id,
        created_at=operation.created_at,
        updated_at=operation.updated_at,
        last_vector_synced_at=operation.last_vector_synced_at,
        last_vector_sync_error=operation.last_vector_sync_error,
        last_vector_sync_failed_at=operation.last_vector_sync_failed_at,
    )
