"""Authorize agent ``file_ref`` values and build extract sources."""

from __future__ import annotations

from langchain_core.runnables import RunnableConfig

from apps.shared.common.exceptions import ResourceNotFoundError
from apps.shared.common.file_ref import AgentFileRefError, parse_agent_file_ref
from apps.shared.infra.db.session import app_db_session
from apps.shared.media_processing.domain import MediaKind
from apps.shared.media_processing.service import MediaProcessingService
from apps.shared.media_processing.validation import media_format_for_filename
from apps.shared.user_workspace.service import UserWorkspaceService
from apps.tenant_app_service.agents.domain import AgentRuntimeContext
from apps.tenant_app_service.agents.extract.authorized_source import AuthorizedFileSource, sha256_hex
from apps.tenant_app_service.agents.extract.ensure_extracted import read_media_bytes
from apps.tenant_app_service.agents.tools.media.trigger_access import admitted_agent_run

_UNAVAILABLE = "File is not available."


async def authorize_file_source(
    file_ref: str,
    *,
    runtime: AgentRuntimeContext,
    config: RunnableConfig,
    expected_kind: MediaKind,
) -> AuthorizedFileSource:
    if not runtime.thread_id:
        raise ResourceNotFoundError(_UNAVAILABLE)
    try:
        parsed = parse_agent_file_ref(
            file_ref=file_ref,
            tenant_id=runtime.tenant.tenant_id,
            user_id=runtime.user.user_id,
        )
    except AgentFileRefError as exc:
        raise ResourceNotFoundError(_UNAVAILABLE) from exc

    if parsed.source == "workspace":
        return await _authorize_workspace(parsed.workspace_relative or "", runtime=runtime, expected_kind=expected_kind)

    return await _authorize_media(
        parsed,
        runtime=runtime,
        config=config,
        expected_kind=expected_kind,
    )


async def _authorize_workspace(
    relative: str,
    *,
    runtime: AgentRuntimeContext,
    expected_kind: MediaKind,
) -> AuthorizedFileSource:
    service = UserWorkspaceService.for_actor(tenant_id=runtime.tenant.tenant_id, user_id=runtime.user.user_id)
    media_format = media_format_for_filename(relative)
    if media_format is None or media_format.kind != expected_kind:
        raise ResourceNotFoundError(_UNAVAILABLE)
    data = service.read_file_as_binary(relative)

    async def read() -> bytes:
        return service.read_file_as_binary(relative)

    return AuthorizedFileSource(
        file_ref=relative,
        filename=relative.split("/")[-1],
        mime_type=media_format.mime_type,
        kind=media_format.kind,
        sha256=sha256_hex(data),
        tenant_id=runtime.tenant.tenant_id,
        read_bytes=read,
    )


async def _authorize_media(
    parsed,
    *,
    runtime: AgentRuntimeContext,
    config: RunnableConfig,
    expected_kind: MediaKind,
) -> AuthorizedFileSource:
    if not admitted_agent_run(config, runtime):
        raise ResourceNotFoundError(_UNAVAILABLE)
    if parsed.thread_id != runtime.thread_id or parsed.media_id is None:
        raise ResourceNotFoundError(_UNAVAILABLE)

    async with app_db_session() as db:
        asset = await MediaProcessingService(db).get(runtime.tenant.tenant_id, runtime.thread_id, parsed.media_id)
        if (
            asset is None
            or asset.created_by != runtime.user.user_id
            or asset.pinned_message_id is None
            or asset.kind != expected_kind
        ):
            raise ResourceNotFoundError(_UNAVAILABLE)
        if asset.storage_ref != parsed.canonical_ref:
            raise ResourceNotFoundError(_UNAVAILABLE)
        filename = asset.filename
        mime_type = asset.mime_type
        kind = asset.kind
        sha256 = asset.sha256
        pinned_message_id = asset.pinned_message_id

    media_id = parsed.media_id
    thread_id = runtime.thread_id
    tenant_id = runtime.tenant.tenant_id

    async def read() -> bytes:
        return await read_media_bytes(tenant_id, thread_id, media_id)

    return AuthorizedFileSource(
        file_ref=parsed.canonical_ref,
        filename=filename,
        mime_type=mime_type,
        kind=kind,
        sha256=sha256,
        tenant_id=tenant_id,
        thread_id=thread_id,
        media_id=media_id,
        pinned_message_id=pinned_message_id,
        read_bytes=read,
    )
