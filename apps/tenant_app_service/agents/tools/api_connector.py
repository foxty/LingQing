"""Agent tools for API connector inspection and invocation."""

from __future__ import annotations

import json
from typing import Any

from langchain_core.runnables import RunnableConfig
from langchain_core.tools import tool
from pydantic import BaseModel, Field

from apps.shared.common.domain.actor import ActorContext
from apps.shared.common.exceptions import IntegrationNotConnectedError, ValidationError
from apps.shared.external_systems.api_connector.agent_hints import call_external_api_client_error_hint
from apps.shared.external_systems.api_connector.http_body import BinaryHttpBody
from apps.shared.external_systems.api_connector.response_body import body_for_json_api
from apps.shared.external_systems.api_connector.schemas import ApiOperationCallParameters
from apps.shared.external_systems.application.wiring import api_connector_execution_service
from apps.shared.infra.db.session import app_db_session
from apps.shared.infra.logging import get_logger
from apps.shared.user_workspace.binary_delivery import spool_binary_to_user_workspace
from apps.tenant_app_service.agents.context import extract_runtime_context
from apps.tenant_app_service.agents.tools.integration_tool_errors import tool_result_from_integration_not_connected
from apps.tenant_app_service.agents.tools.tool_result import ToolResult

logger = get_logger(__name__)

# Soft threshold: log only (full body returned). Hard cap: emergency struct halving for oversized JSON.
RESPONSE_BODY_WARN_CHARS = 32_000
RESPONSE_BODY_HARD_MAX_CHARS = 128_000
# Backward-compatible name for tests / metrics.
RESPONSE_BODY_MAX_CHARS = RESPONSE_BODY_HARD_MAX_CHARS

_TRUNCATION_HINT = (
    "Response exceeded the tool hard size limit; body was reduced structurally. "
    "Use a smaller page/limit, narrow the query, or call again with output_workspace_path "
    "for large/binary payloads."
)


def _to_response_text(body) -> str:
    if isinstance(body, str):
        return body
    try:
        return json.dumps(body, ensure_ascii=False, default=str)
    except Exception:
        return str(body)


def _halve_largest_list(value: Any) -> tuple[Any, bool]:
    """Cut the longest list in half (keep the prefix). Returns (value, changed)."""
    if isinstance(value, list):
        if len(value) <= 1:
            if not value:
                return value, False
            item, changed = _halve_largest_list(value[0])
            return [item], changed
        keep = max(1, len(value) // 2)
        return value[:keep], True

    if isinstance(value, dict):
        list_keys = [(key, child) for key, child in value.items() if isinstance(child, list) and len(child) > 1]
        if list_keys:
            key, child = max(list_keys, key=lambda pair: len(pair[1]))
            keep = max(1, len(child) // 2)
            return {**value, key: child[:keep]}, True
        for key, child in value.items():
            shrunk, changed = _halve_largest_list(child)
            if changed:
                return {**value, key: shrunk}, True
        return value, False

    return value, False


def _prepare_api_body_for_agent(
    body: Any,
    *,
    hard_max_chars: int = RESPONSE_BODY_HARD_MAX_CHARS,
) -> tuple[Any, dict[str, Any]]:
    """Pass through full connector bodies unless above hard_max; warn when large."""
    original_chars = len(_to_response_text(body))
    if original_chars >= RESPONSE_BODY_WARN_CHARS:
        logger.warning(
            "call_external_api large response body",
            extra={"body_chars": original_chars, "warn_threshold": RESPONSE_BODY_WARN_CHARS},
        )

    outgoing = body
    truncated = False
    while len(_to_response_text(outgoing)) > hard_max_chars:
        outgoing, changed = _halve_largest_list(outgoing)
        truncated = True
        if not changed:
            break

    size = len(_to_response_text(outgoing))
    meta: dict[str, Any] = {
        "body_total_chars": original_chars,
        "body_returned_chars": size,
        "body_truncated": truncated,
    }
    if truncated:
        meta["truncation_hint"] = _TRUNCATION_HINT
    return outgoing, meta


# Deprecated alias (tests).
_compact_api_body_for_agent = _prepare_api_body_for_agent


def _runtime_actor(config: RunnableConfig):
    runtime = extract_runtime_context(config)
    actor = ActorContext(
        tenant_id=runtime.user.tenant_id,
        user_id=runtime.user.user_id,
        user_role=runtime.user.role,
    )
    allowed_ids = runtime.capability_profile.allowed_api_connector_ids if runtime.capability_profile else None
    return runtime, actor, allowed_ids


class GetApiConnectorInfoInput(BaseModel):
    connector_id: int = Field(..., description="Internal connector ID from a search_apis result")


class GetApiOperationDetailInput(BaseModel):
    operation_id: int = Field(..., description="Internal operation ID from a search_apis result")


class CallExternalApiInput(BaseModel):
    operation_id: int = Field(..., description="Internal operation ID from a search_apis result")
    parameters: ApiOperationCallParameters = Field(
        default_factory=ApiOperationCallParameters,
        description="Path/query/header/body parameters for the operation call",
    )
    output_workspace_path: str | None = Field(
        default=None,
        description="When set, binary response bodies are written under threads/… in the user workspace.",
    )


@tool(args_schema=GetApiConnectorInfoInput)
async def get_api_connector_info(
    connector_id: int,
    config: RunnableConfig,
) -> ToolResult:
    """Fetch connector-level description, connection status, and agent instructions once.

    Call this once per connector after ``search_apis`` when provider guidance is needed.
    Do not request connector instructions for every operation.
    """
    try:
        runtime, actor, allowed_ids = _runtime_actor(config)
    except ValueError as exc:
        return ToolResult.error_result(str(exc), code="API_CONNECTOR_INVALID_CONTEXT")

    if allowed_ids is not None and connector_id not in allowed_ids:
        return ToolResult.error_result("Access denied to API connector", code="API_CONNECTOR_FORBIDDEN")

    async with app_db_session() as session:
        from apps.shared.external_systems.api_connector.service import ApiConnectorService

        service = ApiConnectorService(tenant_id=runtime.user.tenant_id, db_session=session)
        connector = await service.get_connector_for_actor(connector_id=connector_id, actor=actor)
        return ToolResult.success(
            {
                "connector_id": connector.id,
                "connector_name": connector.name,
                "description": connector.description,
                "base_url": connector.base_url,
                "credential_mode": connector.credential_mode,
                "connection_status": connector.user_connection_status,
                "agent_instructions": connector.agent_instructions,
            }
        )


@tool(args_schema=GetApiOperationDetailInput)
async def get_api_operation_detail(
    operation_id: int,
    config: RunnableConfig,
) -> ToolResult:
    """Fetch one API operation's metadata and request/response schemas.

    Use after ``search_apis`` when the operation contract is unclear. For connector-level
    guidance, call ``get_api_connector_info`` once instead.
    """
    try:
        runtime, actor, allowed_ids = _runtime_actor(config)
    except ValueError as exc:
        return ToolResult.error_result(str(exc), code="API_CONNECTOR_INVALID_CONTEXT")

    async with app_db_session() as session:
        from apps.shared.external_systems.api_connector.service import ApiConnectorService

        service = ApiConnectorService(tenant_id=runtime.user.tenant_id, db_session=session)
        row, connector = await service.get_operation_by_id_for_actor(
            operation_id=operation_id,
            actor=actor,
        )
        if allowed_ids is not None and connector.id not in allowed_ids:
            return ToolResult.error_result("Access denied to API operation", code="API_CONNECTOR_FORBIDDEN")
        return ToolResult.success(
            {
                "operation_id": row.id,
                "operation_uid": row.operation_uid,
                "connector_id": connector.id,
                "connector_name": connector.name,
                "connector_base_url": connector.base_url,
                "method": row.method,
                "path": row.path_template,
                "summary": row.summary,
                "request_schema": row.request_schema,
                "response_schema": row.response_schema,
            }
        )


@tool(args_schema=CallExternalApiInput)
async def call_external_api(
    operation_id: int,
    config: RunnableConfig,
    parameters: ApiOperationCallParameters | None = None,
    output_workspace_path: str | None = None,
) -> ToolResult:
    """Execute one external API operation with runtime parameters.

    Prefer upstream filtering/pagination in ``parameters.query``. JSON/text responses are returned
    up to a tool size budget (status ``partial`` when truncated). Binary responses return metadata
    unless ``output_workspace_path`` is set (e.g. threads/<thread_id>/file.docx).
    """
    try:
        runtime, actor, allowed_ids = _runtime_actor(config)
    except ValueError as exc:
        return ToolResult.error_result(str(exc), code="API_CONNECTOR_INVALID_CONTEXT")

    try:
        async with app_db_session() as session:
            return await _call_external_api_in_session(
                session=session,
                runtime=runtime,
                actor=actor,
                allowed_ids=allowed_ids,
                operation_id=operation_id,
                parameters=parameters,
                output_workspace_path=output_workspace_path,
            )
    except IntegrationNotConnectedError as exc:
        return tool_result_from_integration_not_connected(exc)


async def _call_external_api_in_session(
    *,
    session,
    runtime,
    actor,
    allowed_ids,
    operation_id: int,
    parameters: ApiOperationCallParameters | None,
    output_workspace_path: str | None = None,
) -> ToolResult:
    if allowed_ids is not None:
        from apps.shared.external_systems.api_connector.service import ApiConnectorService

        service = ApiConnectorService(tenant_id=runtime.user.tenant_id, db_session=session)
        _row, connector = await service.get_operation_by_id_for_actor(
            operation_id=operation_id,
            actor=actor,
        )
        if connector.id not in allowed_ids:
            return ToolResult.error_result("Access denied to API operation", code="API_CONNECTOR_FORBIDDEN")

    exec_service = api_connector_execution_service(runtime.user.tenant_id, session)
    result = await exec_service.execute_operation_by_id_for_actor(
        operation_id=operation_id,
        actor=actor,
        parameters=parameters or ApiOperationCallParameters(),
    )
    if result.error:
        hint = call_external_api_client_error_hint(status_code=result.status_code)
        return ToolResult.error_result(
            result.error,
            code="API_CONNECTOR_CALL_FAILED",
            hint=hint,
            metadata={
                "status_code": result.status_code,
                "elapsed_ms": result.elapsed_ms,
            },
        )
    if isinstance(result.body, BinaryHttpBody):
        if output_workspace_path:
            try:
                spooled = spool_binary_to_user_workspace(
                    result.body,
                    actor=actor,
                    workspace_path=output_workspace_path,
                )
            except ValidationError as exc:
                return ToolResult.error_result(str(exc), code="API_CONNECTOR_WORKSPACE_SPOOL_FAILED")
            payload = {
                "status_code": result.status_code,
                "body": spooled,
                "body_total_chars": len(_to_response_text(spooled)),
                "body_returned_chars": len(_to_response_text(spooled)),
                "body_truncated": False,
            }
            return ToolResult.success(payload, metadata={"elapsed_ms": result.elapsed_ms})
    body_for_agent = body_for_json_api(result.body)
    compacted_body, body_meta = _prepare_api_body_for_agent(body_for_agent)
    payload = {
        "status_code": result.status_code,
        "body": compacted_body,
        **body_meta,
    }
    metadata = {"elapsed_ms": result.elapsed_ms}
    if body_meta.get("body_truncated"):
        return ToolResult.partial(payload, metadata=metadata)
    return ToolResult.success(payload, metadata=metadata)
