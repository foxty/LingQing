"""API connector management and invocation routes."""

from __future__ import annotations

from fastapi import APIRouter, Body, Depends, HTTPException, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from apps.shared.authz.ta_permissions import TenantAppPermissions as Permissions
from apps.shared.authz.ta_rbac import role_has_permission
from apps.shared.common.domain.actor import ActorContext
from apps.shared.common.domain.types import RESOURCE_TYPE_API_CONNECTOR
from apps.shared.core.auth import require_permission
from apps.shared.external_systems.api_connector.adapters import auth_config_to_dict, operation_domain_to_response
from apps.shared.external_systems.api_connector.domain import OperationStatus
from apps.shared.external_systems.api_connector.schemas import (
    ApiConnectorCreateRequest,
    ApiConnectorListResponse,
    ApiConnectorOAuthStartResponse,
    ApiConnectorResponse,
    ApiConnectorUpdateRequest,
    ApiOperationCallRequest,
    ApiOperationCallResponse,
    ApiOperationCreateRequest,
    ApiOperationResponse,
    ApiOperationSearchResponse,
    ApiOperationStatsResponse,
    ApiOperationStatusUpdateRequest,
    ApiOperationUpdateRequest,
    SyncSchemaRequest,
    SyncSchemaResponse,
)
from apps.shared.external_systems.api_connector.service import ApiConnectorService
from apps.shared.external_systems.application.wiring import api_connector_execution_service
from apps.shared.external_systems.credentials.dtos import (
    UserIntegrationConnectionResponse,
    UserIntegrationConnectionSummaryListResponse,
    UserIntegrationConnectionTestResponse,
    UserIntegrationConnectionUpsertRequest,
)
from apps.shared.external_systems.credentials.service import UserIntegrationCredentialService
from apps.shared.external_systems.oauth import IntegrationOAuthFlow
from apps.shared.external_systems.oauth.protocol_fields import (
    strip_client_supplied_protocol_fields,
)
from apps.shared.external_systems.packs.loader import ApiConnectorPackCatalog
from apps.shared.infra.db.session import get_db
from apps.shared.infra.logging import get_logger
from apps.shared.schemas.pagination import PaginatedResponse
from apps.shared.schemas.user import UserDTO
from apps.shared.tag.adapters import domain_tag_value_to_api
from apps.shared.tag.schemas import TagBindingCreateRequest, TagValueDTO
from apps.shared.tag.service import TagService
from apps.tenant_app_service.routers.integration_pack_schemas import SyncPackResponse

logger = get_logger(__name__)

router = APIRouter(prefix="/api-connectors", tags=["api-connectors"])


async def _service(db: AsyncSession, tenant_id: int) -> ApiConnectorService:
    return ApiConnectorService(tenant_id=tenant_id, db_session=db)


def _create_tag_service(db: AsyncSession, tenant_id: int) -> TagService:
    return TagService.create(tenant_id, db)


def _actor_ctx(current_user: UserDTO) -> ActorContext:
    return ActorContext(
        tenant_id=current_user.tenant_id,
        user_id=current_user.id,
        user_role=current_user.role,
    )


async def _assert_internal_egress_manage_permission(
    db: AsyncSession,
    current_user: UserDTO,
) -> None:
    allowed = await role_has_permission(
        db=db,
        tenant_id=current_user.tenant_id,
        role_key=current_user.role,
        permission=Permissions.API_CONNECTORS_MANAGE,
    )
    if not allowed:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Internal API connectors require api_connectors.manage permission.",
        )


@router.post("", response_model=ApiConnectorResponse, status_code=status.HTTP_201_CREATED)
async def create_connector(
    payload: ApiConnectorCreateRequest,
    db: AsyncSession = Depends(get_db),
    current_user: UserDTO = Depends(require_permission(Permissions.API_CONNECTORS_CREATE)),
):
    if payload.allow_internal_traffic:
        await _assert_internal_egress_manage_permission(db, current_user)
    service = await _service(db, current_user.tenant_id)
    return await service.create_connector(
        owner_id=current_user.id,
        name=payload.name,
        description=payload.description,
        base_url=payload.base_url,
        allow_internal_traffic=payload.allow_internal_traffic,
        auth_type=payload.auth_type,
        auth_config=strip_client_supplied_protocol_fields(auth_config_to_dict(payload.auth_config)),
        rate_policy=payload.rate_policy.to_domain(),
        schema_source_type=payload.schema_source_type,
        schema_source_url=payload.schema_source_url,
        credential_mode=payload.credential_mode,
        execution_rules=payload.execution_rules.to_domain(),
    )


@router.get("", response_model=ApiConnectorListResponse)
async def list_connectors(
    page: int = Query(1, ge=1, description="Page number (1-indexed)"),
    page_size: int = Query(100, ge=1, le=100, description="Items per page"),
    query: str | None = Query(None, min_length=1, description="Search query"),
    db: AsyncSession = Depends(get_db),
    current_user: UserDTO = Depends(require_permission(Permissions.API_CONNECTORS_READ)),
):
    service = await _service(db, current_user.tenant_id)
    items, pagination = await service.list_connectors_paginated_for_actor(
        actor=_actor_ctx(current_user),
        page=page,
        page_size=page_size,
        query=query,
    )
    return ApiConnectorListResponse(
        items=items,
        total=pagination.total,
        page=pagination.page,
        page_size=pagination.page_size,
        total_pages=pagination.total_pages,
    )


@router.get("/{connector_id}/connections/me", response_model=UserIntegrationConnectionResponse)
async def get_my_api_connector_connection(
    connector_id: int,
    db: AsyncSession = Depends(get_db),
    current_user: UserDTO = Depends(require_permission(Permissions.API_CONNECTORS_READ)),
):
    actor = _actor_ctx(current_user)
    service = await _service(db, current_user.tenant_id)
    await service.get_connector_for_actor(connector_id=connector_id, actor=actor)
    cred_service = UserIntegrationCredentialService(db)
    return await cred_service.get_my_connection_api_connector(actor=actor, connector_id=connector_id)


@router.put("/{connector_id}/connections/me", response_model=UserIntegrationConnectionResponse)
async def upsert_my_api_connector_connection(
    connector_id: int,
    body: UserIntegrationConnectionUpsertRequest,
    db: AsyncSession = Depends(get_db),
    current_user: UserDTO = Depends(require_permission(Permissions.API_CONNECTORS_READ)),
):
    actor = _actor_ctx(current_user)
    service = await _service(db, current_user.tenant_id)
    await service.get_connector_for_actor(connector_id=connector_id, actor=actor)
    cred_service = UserIntegrationCredentialService(db)
    return await cred_service.upsert_api_connector_connection(
        actor=actor,
        connector_id=connector_id,
        body=body,
    )


@router.delete("/{connector_id}/connections/me", status_code=status.HTTP_204_NO_CONTENT)
async def delete_my_api_connector_connection(
    connector_id: int,
    db: AsyncSession = Depends(get_db),
    current_user: UserDTO = Depends(require_permission(Permissions.API_CONNECTORS_READ)),
):
    actor = _actor_ctx(current_user)
    service = await _service(db, current_user.tenant_id)
    await service.get_connector_for_actor(connector_id=connector_id, actor=actor)
    cred_service = UserIntegrationCredentialService(db)
    await cred_service.disconnect_api_connector(actor=actor, connector_id=connector_id)


@router.post("/{connector_id}/connections/me/test", response_model=UserIntegrationConnectionTestResponse)
async def test_my_api_connector_connection(
    connector_id: int,
    body: UserIntegrationConnectionUpsertRequest | None = Body(default=None),
    db: AsyncSession = Depends(get_db),
    current_user: UserDTO = Depends(require_permission(Permissions.API_CONNECTORS_READ)),
):
    actor = _actor_ctx(current_user)
    service = await _service(db, current_user.tenant_id)
    await service.get_connector_for_actor(connector_id=connector_id, actor=actor)
    cred_service = UserIntegrationCredentialService(db)
    return await cred_service.test_api_connector_connection(
        actor=actor,
        connector_id=connector_id,
        body=body,
    )


@router.post("/{connector_id}/oauth/start", response_model=ApiConnectorOAuthStartResponse)
async def start_my_api_connector_oauth(
    connector_id: int,
    db: AsyncSession = Depends(get_db),
    current_user: UserDTO = Depends(require_permission(Permissions.API_CONNECTORS_READ)),
):
    actor = _actor_ctx(current_user)
    service = await _service(db, current_user.tenant_id)
    await service.get_connector_for_actor(connector_id=connector_id, actor=actor)
    authorization_url = await IntegrationOAuthFlow(db).start(
        actor=actor,
        resource_type=RESOURCE_TYPE_API_CONNECTOR,
        resource_id=connector_id,
    )
    return ApiConnectorOAuthStartResponse(authorization_url=authorization_url)


@router.get("/{connector_id}/connections", response_model=UserIntegrationConnectionSummaryListResponse)
async def list_api_connector_connections(
    connector_id: int,
    db: AsyncSession = Depends(get_db),
    current_user: UserDTO = Depends(require_permission(Permissions.API_CONNECTORS_MANAGE)),
):
    actor = _actor_ctx(current_user)
    service = await _service(db, current_user.tenant_id)
    await service.get_connector_for_actor(connector_id=connector_id, actor=actor)
    cred_service = UserIntegrationCredentialService(db)
    return await cred_service.list_api_connector_connections(actor=actor, connector_id=connector_id)


@router.get(
    "/{connector_id}/connections/users/{user_id}",
    response_model=UserIntegrationConnectionResponse,
)
async def get_user_api_connector_connection(
    connector_id: int,
    user_id: int,
    db: AsyncSession = Depends(get_db),
    current_user: UserDTO = Depends(require_permission(Permissions.API_CONNECTORS_MANAGE)),
):
    actor = _actor_ctx(current_user)
    service = await _service(db, current_user.tenant_id)
    await service.get_connector_for_actor(connector_id=connector_id, actor=actor)
    cred_service = UserIntegrationCredentialService(db)
    return await cred_service.get_user_connection_api_connector(
        actor=actor,
        binding_user_id=user_id,
        connector_id=connector_id,
    )


@router.put(
    "/{connector_id}/connections/users/{user_id}",
    response_model=UserIntegrationConnectionResponse,
)
async def admin_upsert_user_api_connector_connection(
    connector_id: int,
    user_id: int,
    body: UserIntegrationConnectionUpsertRequest,
    db: AsyncSession = Depends(get_db),
    current_user: UserDTO = Depends(require_permission(Permissions.API_CONNECTORS_MANAGE)),
):
    actor = _actor_ctx(current_user)
    service = await _service(db, current_user.tenant_id)
    await service.get_connector_for_actor(connector_id=connector_id, actor=actor)
    cred_service = UserIntegrationCredentialService(db)
    return await cred_service.admin_upsert_api_connector_connection(
        actor=actor,
        target_user_id=user_id,
        connector_id=connector_id,
        body=body,
    )


@router.delete(
    "/{connector_id}/connections/users/{user_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
async def admin_delete_user_api_connector_connection(
    connector_id: int,
    user_id: int,
    db: AsyncSession = Depends(get_db),
    current_user: UserDTO = Depends(require_permission(Permissions.API_CONNECTORS_MANAGE)),
):
    actor = _actor_ctx(current_user)
    service = await _service(db, current_user.tenant_id)
    await service.get_connector_for_actor(connector_id=connector_id, actor=actor)
    cred_service = UserIntegrationCredentialService(db)
    await cred_service.admin_disconnect_api_connector(
        actor=actor,
        target_user_id=user_id,
        connector_id=connector_id,
    )


@router.post(
    "/{connector_id}/connections/users/{user_id}/test",
    response_model=UserIntegrationConnectionTestResponse,
)
async def admin_test_user_api_connector_connection(
    connector_id: int,
    user_id: int,
    body: UserIntegrationConnectionUpsertRequest | None = Body(default=None),
    db: AsyncSession = Depends(get_db),
    current_user: UserDTO = Depends(require_permission(Permissions.API_CONNECTORS_MANAGE)),
):
    actor = _actor_ctx(current_user)
    service = await _service(db, current_user.tenant_id)
    await service.get_connector_for_actor(connector_id=connector_id, actor=actor)
    cred_service = UserIntegrationCredentialService(db)
    return await cred_service.test_api_connector_connection(
        actor=actor,
        connector_id=connector_id,
        body=body,
        binding_user_id=user_id,
    )


@router.get("/{connector_id}", response_model=ApiConnectorResponse)
async def get_connector(
    connector_id: int,
    db: AsyncSession = Depends(get_db),
    current_user: UserDTO = Depends(require_permission(Permissions.API_CONNECTORS_READ)),
):
    service = await _service(db, current_user.tenant_id)
    return await service.get_connector_for_actor(
        connector_id=connector_id,
        actor=_actor_ctx(current_user),
    )


@router.patch("/{connector_id}", response_model=ApiConnectorResponse)
async def update_connector(
    connector_id: int,
    payload: ApiConnectorUpdateRequest,
    db: AsyncSession = Depends(get_db),
    current_user: UserDTO = Depends(
        require_permission([Permissions.API_CONNECTORS_CREATE, Permissions.API_CONNECTORS_MANAGE])
    ),
):
    if payload.allow_internal_traffic:
        await _assert_internal_egress_manage_permission(db, current_user)
    service = await _service(db, current_user.tenant_id)
    update_fields = payload.model_dump(exclude_unset=True, exclude={"rate_policy"})
    if update_fields.get("auth_config"):
        update_fields["auth_config"] = strip_client_supplied_protocol_fields(dict(update_fields["auth_config"]))
    if payload.rate_policy is not None:
        update_fields["rate_policy"] = payload.rate_policy.to_domain()
    if payload.execution_rules is not None:
        update_fields["execution_rules"] = payload.execution_rules.to_domain()

    return await service.update_connector_for_actor(
        connector_id=connector_id,
        actor=_actor_ctx(current_user),
        **update_fields,
    )


@router.delete("/{connector_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_connector(
    connector_id: int,
    db: AsyncSession = Depends(get_db),
    current_user: UserDTO = Depends(
        require_permission([Permissions.API_CONNECTORS_CREATE, Permissions.API_CONNECTORS_MANAGE])
    ),
):
    service = await _service(db, current_user.tenant_id)
    await service.delete_connector_for_actor(connector_id=connector_id, actor=_actor_ctx(current_user))


@router.post("/{connector_id}/sync-pack", response_model=SyncPackResponse)
async def sync_pack_manifest(
    connector_id: int,
    db: AsyncSession = Depends(get_db),
    current_user: UserDTO = Depends(
        require_permission([Permissions.API_CONNECTORS_CREATE, Permissions.API_CONNECTORS_MANAGE])
    ),
):
    service = await _service(db, current_user.tenant_id)
    connector, summary = await service.sync_installed_pack_for_connector_for_actor(
        actor=_actor_ctx(current_user),
        connector_id=connector_id,
        catalog=ApiConnectorPackCatalog(),
    )
    return SyncPackResponse(connector=connector, summary=summary)


@router.post("/{connector_id}/sync-schema", response_model=SyncSchemaResponse)
async def sync_schema(
    connector_id: int,
    payload: SyncSchemaRequest,
    db: AsyncSession = Depends(get_db),
    current_user: UserDTO = Depends(
        require_permission([Permissions.API_CONNECTORS_CREATE, Permissions.API_CONNECTORS_MANAGE])
    ),
):
    service = await _service(db, current_user.tenant_id)
    summary = await service.sync_operations_from_schema_for_actor(
        connector_id=connector_id,
        actor=_actor_ctx(current_user),
        file_content=payload.file_content,
    )
    return SyncSchemaResponse(
        operations_created=summary.added,
        added=summary.added,
        updated=summary.updated,
        staled=summary.staled,
        unchanged=summary.unchanged,
    )


@router.post("/{connector_id}/operations", response_model=ApiOperationResponse, status_code=status.HTTP_201_CREATED)
async def add_manual_operation(
    connector_id: int,
    payload: ApiOperationCreateRequest,
    db: AsyncSession = Depends(get_db),
    current_user: UserDTO = Depends(
        require_permission([Permissions.API_CONNECTORS_CREATE, Permissions.API_CONNECTORS_MANAGE])
    ),
):
    service = await _service(db, current_user.tenant_id)
    row = await service.add_manual_operation_for_actor(
        connector_id=connector_id,
        actor=_actor_ctx(current_user),
        method=payload.method,
        path_template=payload.path_template,
        operation_id=payload.operation_id,
        summary=payload.summary,
        description=payload.description,
        tags=payload.tags,
        request_schema=payload.request_schema,
        response_schema=payload.response_schema,
        auth_requirement=payload.auth_requirement,
        risk_level=payload.risk_level,
    )
    return operation_domain_to_response(row)


@router.patch("/operations/{operation_id}/status", response_model=ApiOperationResponse)
async def update_operation_status(
    operation_id: int,
    payload: ApiOperationStatusUpdateRequest,
    db: AsyncSession = Depends(get_db),
    current_user: UserDTO = Depends(
        require_permission([Permissions.API_CONNECTORS_CREATE, Permissions.API_CONNECTORS_MANAGE])
    ),
):
    service = await _service(db, current_user.tenant_id)
    row = await service.update_operation_status_for_actor(
        operation_id=operation_id,
        actor=_actor_ctx(current_user),
        status=payload.status,
    )
    return operation_domain_to_response(row)


@router.patch("/operations/{operation_id}", response_model=ApiOperationResponse)
async def update_operation(
    operation_id: int,
    payload: ApiOperationUpdateRequest,
    db: AsyncSession = Depends(get_db),
    current_user: UserDTO = Depends(
        require_permission([Permissions.API_CONNECTORS_CREATE, Permissions.API_CONNECTORS_MANAGE])
    ),
):
    service = await _service(db, current_user.tenant_id)
    row = await service.update_operation_for_actor(
        operation_id=operation_id,
        actor=_actor_ctx(current_user),
        method=payload.method,
        path_template=payload.path_template,
        operation_id_new=payload.operation_id,
        summary=payload.summary,
        description=payload.description,
        tags=payload.tags,
        request_schema=payload.request_schema,
        response_schema=payload.response_schema,
        auth_requirement=payload.auth_requirement,
        risk_level=payload.risk_level,
    )
    return operation_domain_to_response(row)


@router.delete("/operations/{operation_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_operation(
    operation_id: int,
    db: AsyncSession = Depends(get_db),
    current_user: UserDTO = Depends(
        require_permission([Permissions.API_CONNECTORS_CREATE, Permissions.API_CONNECTORS_MANAGE])
    ),
):
    service = await _service(db, current_user.tenant_id)
    await service.delete_operation_for_actor(
        operation_id=operation_id,
        actor=_actor_ctx(current_user),
    )


@router.get("/{connector_id}/operations", response_model=PaginatedResponse[ApiOperationResponse])
async def list_operations(
    connector_id: int,
    page: int = Query(1, ge=1, description="Page number (1-indexed)"),
    page_size: int = Query(10, ge=1, le=100, description="Items per page"),
    query: str | None = Query(None, min_length=1, description="Search query"),
    status: OperationStatus | None = Query(None, description="Filter by status: active/disabled/stale"),
    db: AsyncSession = Depends(get_db),
    current_user: UserDTO = Depends(
        require_permission([Permissions.API_CONNECTORS_CREATE, Permissions.API_CONNECTORS_MANAGE])
    ),
):
    service = await _service(db, current_user.tenant_id)
    rows, pagination = await service.list_operations_for_actor(
        connector_id=connector_id,
        actor=_actor_ctx(current_user),
        page=page,
        page_size=page_size,
        status=status,
        query=query,
    )
    return PaginatedResponse(
        items=[operation_domain_to_response(row) for row in rows],
        total=pagination.total,
        page=pagination.page,
        page_size=pagination.page_size,
        total_pages=pagination.total_pages,
    )


@router.get("/{connector_id}/operations/stats", response_model=ApiOperationStatsResponse)
async def get_operation_stats(
    connector_id: int,
    db: AsyncSession = Depends(get_db),
    current_user: UserDTO = Depends(
        require_permission([Permissions.API_CONNECTORS_CREATE, Permissions.API_CONNECTORS_MANAGE])
    ),
):
    service = await _service(db, current_user.tenant_id)
    return await service.get_operation_stats_for_actor(
        connector_id=connector_id,
        actor=_actor_ctx(current_user),
    )


@router.get("/operations/search", response_model=ApiOperationSearchResponse)
async def search_operations(
    q: str | None = Query(default=None),
    connector_id: int | None = Query(default=None),
    status: OperationStatus | None = Query(default="active"),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    db: AsyncSession = Depends(get_db),
    current_user: UserDTO = Depends(
        require_permission([Permissions.API_CONNECTORS_CREATE, Permissions.API_CONNECTORS_MANAGE])
    ),
):
    service = await _service(db, current_user.tenant_id)
    rows, pagination = await service.search_operations_for_actor(
        query=q,
        connector_id=connector_id,
        status=status,
        page=page,
        page_size=page_size,
        actor=_actor_ctx(current_user),
    )
    items = [operation_domain_to_response(row) for row in rows]
    return ApiOperationSearchResponse(
        items=items,
        total=pagination.total,
        page=pagination.page,
        page_size=pagination.page_size,
        total_pages=pagination.total_pages,
    )


@router.post("/operations/{operation_uid}/call", response_model=ApiOperationCallResponse)
async def call_operation(
    operation_uid: str,
    payload: ApiOperationCallRequest,
    db: AsyncSession = Depends(get_db),
    current_user: UserDTO = Depends(require_permission(Permissions.API_CONNECTORS_READ)),
):
    exec_service = api_connector_execution_service(current_user.tenant_id, db)
    result = await exec_service.execute_operation_for_actor(
        operation_uid=operation_uid,
        actor=_actor_ctx(current_user),
        parameters=payload.parameters,
    )
    return ApiOperationCallResponse(
        status_code=result.status_code,
        body=result.body,
        headers=result.headers,
        elapsed_ms=result.elapsed_ms,
        error=result.error,
    )


@router.get("/{connector_id}/tags", response_model=list[TagValueDTO], include_in_schema=False)
async def list_connector_tags(
    connector_id: int,
    db: AsyncSession = Depends(get_db),
    current_user: UserDTO = Depends(
        require_permission([Permissions.API_CONNECTORS_CREATE, Permissions.API_CONNECTORS_MANAGE])
    ),
):
    service = await _service(db, current_user.tenant_id)
    await service.get_connector_for_actor(connector_id=connector_id, actor=_actor_ctx(current_user))
    tag_service = _create_tag_service(db, current_user.tenant_id)
    tag_values = await tag_service.list_tags_for_resource(RESOURCE_TYPE_API_CONNECTOR, connector_id)
    return [domain_tag_value_to_api(tv) for tv in tag_values]


@router.post("/{connector_id}/tags", response_model=TagValueDTO, include_in_schema=False)
async def bind_connector_tag(
    connector_id: int,
    payload: TagBindingCreateRequest,
    db: AsyncSession = Depends(get_db),
    current_user: UserDTO = Depends(require_permission(Permissions.TAGS_MANAGE)),
):
    service = await _service(db, current_user.tenant_id)
    await service.get_connector_for_actor(connector_id=connector_id, actor=_actor_ctx(current_user))
    tag_service = _create_tag_service(db, current_user.tenant_id)
    tag_value = await tag_service.bind_tag_value(
        resource_type=RESOURCE_TYPE_API_CONNECTOR,
        resource_id=connector_id,
        tag_value_id=payload.tag_value_id,
        created_by=current_user.id,
    )
    return domain_tag_value_to_api(tag_value)


@router.delete("/{connector_id}/tags/{tag_value_id}", status_code=status.HTTP_204_NO_CONTENT, include_in_schema=False)
async def unbind_connector_tag(
    connector_id: int,
    tag_value_id: int,
    db: AsyncSession = Depends(get_db),
    current_user: UserDTO = Depends(require_permission(Permissions.TAGS_MANAGE)),
):
    service = await _service(db, current_user.tenant_id)
    await service.get_connector_for_actor(connector_id=connector_id, actor=_actor_ctx(current_user))
    tag_service = _create_tag_service(db, current_user.tenant_id)
    await tag_service.unbind_tag_value(
        resource_type=RESOURCE_TYPE_API_CONNECTOR,
        resource_id=connector_id,
        tag_value_id=tag_value_id,
    )
