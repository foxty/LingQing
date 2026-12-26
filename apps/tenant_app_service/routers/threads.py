"""Unified thread management router.

Handles both thread metadata (title, timestamps) and conversation history (messages).
Previously split between threads.py and history.py, now consolidated for better API design.
"""

from urllib.parse import quote
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Response, UploadFile
from sqlalchemy.ext.asyncio import AsyncSession

from apps.shared.artifact.schemas import ArtifactResponse
from apps.shared.authz.ta_permissions import TenantAppPermissions as Permissions
from apps.shared.common.domain.actor import ActorContext
from apps.shared.common.exceptions import (
    AuthorizationError,
    InternalServiceError,
    ResourceNotFoundError,
    ValidationError,
)
from apps.shared.core.auth import require_permission, require_permission_released
from apps.shared.infra.db.session import get_db
from apps.shared.infra.logging import get_logger
from apps.shared.schemas.user import UserDTO
from apps.tenant_app_service.chat.application.chat_attachments import (
    MAX_UPLOAD_BYTES,
    ingest_chat_media,
    pin_chat_media,
    read_chat_media,
)
from apps.tenant_app_service.chat.application.ingress_mapper import build_human_admit_payload
from apps.tenant_app_service.chat.dtos.content_parts import MediaPart
from apps.tenant_app_service.chat.schemas import (
    ActiveRunResponse,
    AgentRunSummary,
    CancelAgentRunResponse,
    ChatRequest,
    ConversationHistoryResponse,
    Message,
    SendThreadMessageRequest,
    SendThreadMessageResponse,
    SimpleMessage,
    ThreadCreate,
    ThreadResponse,
    ThreadTimelineResponse,
    ThreadUpdate,
    TriggerRunsResponse,
)
from apps.tenant_app_service.chat.thread_run_service import ThreadRunService
from apps.tenant_app_service.chat.thread_service import ThreadService

router = APIRouter(prefix="/threads", tags=["threads"], include_in_schema=False)

logger = get_logger(__name__)


def _assert_user_owns_thread(thread, current_user: UserDTO) -> None:
    if thread.tenant_id != current_user.tenant_id or thread.user_id != current_user.id:
        raise AuthorizationError("Access denied")


@router.post("/{thread_id}/chat-media", response_model=MediaPart, status_code=201)
async def upload_chat_media(
    thread_id: str,
    file: UploadFile,
    current_user: UserDTO = Depends(require_permission_released(Permissions.CHAT_ACCESS)),
):
    """Upload a private thread attachment before the user submits a message."""
    data = await file.read(MAX_UPLOAD_BYTES + 1)
    return await ingest_chat_media(
        tenant_id=current_user.tenant_id,
        thread_id=thread_id,
        user_id=current_user.id,
        filename=file.filename or "attachment",
        data=data,
        mime_type=file.content_type,
    )


@router.get("/{thread_id}/chat-media/{media_id}")
async def get_chat_media(
    thread_id: str,
    media_id: UUID,
    current_user: UserDTO = Depends(require_permission_released(Permissions.CHAT_ACCESS)),
):
    """Serve inert image/audio previews and downloadable documents to the thread owner."""
    part, data = await read_chat_media(user=current_user, thread_id=thread_id, media_id=media_id)
    disposition = "inline" if part.type in {"image", "audio"} else "attachment"
    return Response(
        data,
        media_type=part.mime_type if disposition == "inline" else "application/octet-stream",
        headers={
            "Content-Disposition": f"{disposition}; filename*=UTF-8''{quote(part.filename, safe='')}",
            "Cache-Control": "private, no-store",
            "X-Content-Type-Options": "nosniff",
        },
    )


# ============================================================================
# Thread Metadata Operations
# ============================================================================


@router.post("", response_model=ThreadResponse)
async def create_thread(
    request: ThreadCreate,
    current_user: UserDTO = Depends(require_permission(Permissions.CHAT_ACCESS)),
    db: AsyncSession = Depends(get_db),
):
    """Create a new thread.

    Args:
        request: Thread creation request
        current_user: Current authenticated user
        db: Database session

    Returns:
        Created thread metadata
    """
    chat_service = ThreadService(current_user.tenant_id, db)

    thread = await chat_service.create_thread(
        user_id=current_user.id,
        agent_id=request.agent_id,
        title=request.title,
        first_message=request.first_message,
    )

    return ThreadResponse(
        id=thread.id,
        tenant_id=thread.tenant_id,
        user_id=thread.user_id,
        agent_id=thread.agent_id,
        title=thread.title,
        message_count=thread.message_count,
        created_at=thread.created_at,
        updated_at=thread.updated_at,
    )


@router.get("", response_model=list[ThreadResponse])
async def list_threads(
    agent_id: int | None = Query(None, description="Filter threads by agent ID"),
    current_user: UserDTO = Depends(require_permission(Permissions.CHAT_ACCESS)),
    db: AsyncSession = Depends(get_db),
):
    """List all threads for the current user.

    Args:
        agent_id: Optional agent ID to filter threads by specific agent
        current_user: Current authenticated user
        db: Database session

    Returns:
        List of threads ordered by updated_at desc
    """
    chat_service = ThreadService(current_user.tenant_id, db)
    actor = ActorContext(tenant_id=current_user.tenant_id, user_id=current_user.id, user_role=current_user.role)

    threads = await chat_service.list_user_threads(current_user.id, agent_id=agent_id, actor=actor)

    return [
        ThreadResponse(
            id=t.id,
            tenant_id=t.tenant_id,
            user_id=t.user_id,
            agent_id=t.agent_id,
            title=t.title,
            message_count=t.message_count,
            created_at=t.created_at,
            updated_at=t.updated_at,
        )
        for t in threads
    ]


@router.get("/{thread_id}", response_model=ThreadResponse)
async def get_thread(
    thread_id: str,
    current_user: UserDTO = Depends(require_permission(Permissions.CHAT_ACCESS)),
    db: AsyncSession = Depends(get_db),
):
    """Get thread metadata.

    Args:
        thread_id: Thread ID
        current_user: Current authenticated user
        db: Database session

    Returns:
        Thread metadata (without messages)

    Raises:
        HTTPException: If thread not found or unauthorized
    """
    chat_service = ThreadService(current_user.tenant_id, db)

    thread = await chat_service.get_thread(thread_id)
    if not thread:
        raise ResourceNotFoundError(f"Thread {thread_id} not found")

    _assert_user_owns_thread(thread, current_user)

    return ThreadResponse(
        id=thread.id,
        tenant_id=thread.tenant_id,
        user_id=thread.user_id,
        agent_id=thread.agent_id,
        title=thread.title,
        message_count=thread.message_count,
        created_at=thread.created_at,
        updated_at=thread.updated_at,
    )


@router.patch("/{thread_id}", response_model=ThreadResponse)
async def update_thread(
    thread_id: str,
    request: ThreadUpdate,
    current_user: UserDTO = Depends(require_permission(Permissions.CHAT_ACCESS)),
    db: AsyncSession = Depends(get_db),
):
    """Update thread metadata (e.g., title).

    Args:
        thread_id: Thread ID
        request: Thread update request
        current_user: Current authenticated user
        db: Database session

    Returns:
        Updated thread metadata

    Raises:
        HTTPException: If thread not found or unauthorized
    """
    chat_service = ThreadService(current_user.tenant_id, db)

    # Verify thread exists and user owns it
    thread = await chat_service.get_thread(thread_id)
    if not thread:
        raise ResourceNotFoundError(f"Thread {thread_id} not found")
    _assert_user_owns_thread(thread, current_user)

    # Update title
    updated_thread = await chat_service.update_thread_title(thread_id, request.title)
    if not updated_thread:
        raise InternalServiceError("Failed to update thread")

    return ThreadResponse(
        id=updated_thread.id,
        tenant_id=updated_thread.tenant_id,
        user_id=updated_thread.user_id,
        agent_id=updated_thread.agent_id,
        title=updated_thread.title,
        message_count=updated_thread.message_count,
        created_at=updated_thread.created_at,
        updated_at=updated_thread.updated_at,
    )


@router.delete("/{thread_id}")
async def delete_thread(
    thread_id: str,
    current_user: UserDTO = Depends(require_permission(Permissions.CHAT_ACCESS)),
    db: AsyncSession = Depends(get_db),
):
    """Delete a thread and all its messages.

    This removes:
    - Thread metadata from database
    - All conversation messages from checkpointer
    - Associated temporary tables

    Args:
        thread_id: Thread ID
        current_user: Current authenticated user
        db: Database session

    Returns:
        Success message

    Raises:
        HTTPException: If thread not found or unauthorized
    """
    chat_service = ThreadService(current_user.tenant_id, db)

    # Verify thread exists and user owns it
    thread = await chat_service.get_thread(thread_id)
    if not thread:
        raise ResourceNotFoundError(f"Thread {thread_id} not found")
    _assert_user_owns_thread(thread, current_user)

    # Delete thread and all associated data
    success = await chat_service.delete_thread(thread_id)
    if not success:
        raise InternalServiceError("Failed to delete thread")

    return {"message": "Thread and all messages deleted successfully"}


# ============================================================================
# Conversation History Operations (nested under thread)
# ============================================================================


def _run_to_summary(run) -> AgentRunSummary:
    return AgentRunSummary(
        run_id=run.id,
        agent_id=run.agent_id,
        invoke_index=run.invoke_index,
        session_id=run.session_id,
        status=run.status,
    )


@router.post("/{thread_id}/messages", response_model=SendThreadMessageResponse)
async def send_thread_message(
    thread_id: str,
    body: SendThreadMessageRequest,
    current_user: UserDTO = Depends(require_permission(Permissions.CHAT_ACCESS)),
    db: AsyncSession = Depends(get_db),
):
    """Persist a human message on the main timeline and optionally queue agent runs."""
    chat_service = ThreadService(current_user.tenant_id, db)
    thread = await chat_service.get_thread(thread_id)
    if not thread:
        raise ResourceNotFoundError(f"Thread {thread_id} not found")
    _assert_user_owns_thread(thread, current_user)

    agent_ids = body.agent_ids if body.agent_ids is not None else [thread.agent_id]
    if body.agent_ids == []:
        agent_ids = []

    if not body.content and not body.content_parts:
        raise ValidationError("Message content or an attachment is required")
    admitted = await build_human_admit_payload(
        db,
        request=ChatRequest(
            tenant_id=current_user.tenant_id,
            agent_id=thread.agent_id,
            message=SimpleMessage(role="human", content=body.content, content_parts=body.content_parts),
        ),
        user=current_user,
        thread_id=thread_id,
    )
    run_service = ThreadRunService(db, current_user.tenant_id)
    message_id, runs = await run_service.send_human_and_create_runs(
        thread_id=thread_id,
        content=admitted.content,
        agent_ids=agent_ids,
        **({"message_metadata": admitted.metadata} if admitted.metadata else {}),
    )
    if admitted.media_ids:
        await pin_chat_media(
            db, user=current_user, thread_id=thread_id, media_ids=admitted.media_ids, message_id=message_id
        )
    return SendThreadMessageResponse(
        message_id=message_id,
        thread_id=thread_id,
        runs=[_run_to_summary(run) for run in runs],
    )


@router.get("/{thread_id}/timeline", response_model=ThreadTimelineResponse)
async def get_thread_timeline(
    thread_id: str,
    current_user: UserDTO = Depends(require_permission(Permissions.CHAT_ACCESS)),
    db: AsyncSession = Depends(get_db),
):
    """Trigger-anchored main timeline (human + promoted AI)."""
    chat_service = ThreadService(current_user.tenant_id, db)
    thread = await chat_service.get_thread(thread_id)
    if not thread:
        raise ResourceNotFoundError(f"Thread {thread_id} not found")
    _assert_user_owns_thread(thread, current_user)

    messages = await chat_service.get_main_timeline_messages(thread)
    return ThreadTimelineResponse(thread_id=thread_id, messages=messages)


@router.get("/{thread_id}/messages/{trigger_message_id}/runs", response_model=TriggerRunsResponse)
async def list_runs_for_trigger(
    thread_id: str,
    trigger_message_id: str,
    current_user: UserDTO = Depends(require_permission(Permissions.CHAT_ACCESS)),
    db: AsyncSession = Depends(get_db),
):
    chat_service = ThreadService(current_user.tenant_id, db)
    thread = await chat_service.get_thread(thread_id)
    if not thread:
        raise ResourceNotFoundError(f"Thread {thread_id} not found")
    _assert_user_owns_thread(thread, current_user)

    runs = await chat_service.list_runs_for_trigger(thread_id, trigger_message_id)
    return TriggerRunsResponse(
        trigger_message_id=trigger_message_id,
        runs=[_run_to_summary(run) for run in runs],
    )


@router.get("/{thread_id}/messages", response_model=ConversationHistoryResponse)
async def get_thread_messages(
    thread_id: str,
    session_limit: int = Query(
        5,
        ge=1,
        le=50,
        description="Maximum number of sessions to return (returns full messages per session)",
    ),
    before_session_id: str | None = Query(None, description="Cursor session ID for loading older sessions"),
    include_tool_messages: bool | None = Query(
        None,
        description="Whether to include tool messages in history. If omitted, uses server default.",
    ),
    current_user: UserDTO = Depends(require_permission(Permissions.CHAT_ACCESS)),
    db: AsyncSession = Depends(get_db),
):
    """Get conversation history (messages) for a thread.

    Args:
        thread_id: Thread ID
        session_limit: Maximum number of sessions to return
        current_user: Current authenticated user
        db: Database session

    Returns:
        Conversation history with messages

    Raises:
        HTTPException: If thread not found or unauthorized
    """
    chat_service = ThreadService(current_user.tenant_id, db)

    # Verify thread exists and user owns it
    thread = await chat_service.get_thread(thread_id)
    if not thread:
        raise ResourceNotFoundError(f"Thread {thread_id} not found")
    _assert_user_owns_thread(thread, current_user)

    # Get conversation history (loads messages from checkpointer)
    # Note: We pass agent_id from thread metadata
    return await chat_service.get_conversation_history(
        agent_id=thread.agent_id,
        current_user=current_user,
        thread_id=thread_id,
        session_limit=session_limit,
        before_session_id=before_session_id,
        include_tool_messages=include_tool_messages,
    )


@router.get("/{thread_id}/sub-agent/{sub_agent_id}/messages", response_model=ConversationHistoryResponse)
async def get_sub_agent_messages(
    thread_id: str,
    sub_agent_id: str,
    session_id: str = Query(..., description="Session ID for filtering messages"),
    session_limit: int = Query(
        5,
        ge=1,
        le=50,
        description="Maximum number of sessions to return (returns full messages per session)",
    ),
    before_session_id: str | None = Query(None, description="Cursor session ID for loading older sessions"),
    include_tool_messages: bool | None = Query(
        None,
        description="Whether to include tool messages in history. If omitted, uses server default.",
    ),
    current_user: UserDTO = Depends(require_permission(Permissions.CHAT_ACCESS)),
    db: AsyncSession = Depends(get_db),
):
    """Get internal messages from a sub-agent (capability execution details).

    Args:
        thread_id: Parent thread ID
        sub_agent_id: Sub-agent ID
        current_user: Current authenticated user
        db: Database session

    Returns:
        GroupMessagesResponse DTO (group_id will be the sub_agent_id)

    Raises:
        HTTPException: If thread not found or unauthorized
    """
    chat_service = ThreadService(current_user.tenant_id, db)

    # Verify parent thread exists and user owns it
    thread = await chat_service.get_thread(thread_id)
    if not thread:
        raise ResourceNotFoundError(f"Thread {thread_id} not found")
    _assert_user_owns_thread(thread, current_user)
    logger.info(f"Fetching messages for sub-agent {sub_agent_id} in thread {thread_id} with session {session_id}")
    return await chat_service.get_conversation_history(
        agent_id=sub_agent_id,
        current_user=current_user,
        thread_id=thread_id,
        session_id=session_id,
        session_limit=session_limit,
        before_session_id=before_session_id,
        include_tool_messages=include_tool_messages,
    )


@router.get("/{thread_id}/tool-calls/{tool_call_id}", response_model=Message)
async def get_tool_call_detail(
    thread_id: str,
    tool_call_id: str,
    session_id: str | None = Query(None, description="Optional session_id to scope tool call lookup"),
    current_user: UserDTO = Depends(require_permission(Permissions.CHAT_ACCESS)),
    db: AsyncSession = Depends(get_db),
):
    """Get a single tool call detail message for lazy-loading tool card details."""
    chat_service = ThreadService(current_user.tenant_id, db)

    thread = await chat_service.get_thread(thread_id)
    if not thread:
        raise ResourceNotFoundError(f"Thread {thread_id} not found")
    _assert_user_owns_thread(thread, current_user)

    message = await chat_service.get_tool_call_detail(
        thread_id=thread_id,
        tool_call_id=tool_call_id,
        session_id=session_id,
    )
    if not message:
        raise ResourceNotFoundError(f"Tool call detail not found: {tool_call_id}")

    return message


@router.get("/{thread_id}/active-run", response_model=ActiveRunResponse)
async def get_thread_active_run(
    thread_id: str,
    current_user: UserDTO = Depends(require_permission(Permissions.CHAT_ACCESS)),
    db: AsyncSession = Depends(get_db),
):
    """Get active agent run for polling in-progress turns (``session_id`` is observability only)."""
    chat_service = ThreadService(current_user.tenant_id, db)

    thread = await chat_service.get_thread(thread_id)
    if not thread:
        raise ResourceNotFoundError(f"Thread {thread_id} not found")
    _assert_user_owns_thread(thread, current_user)

    return await chat_service.get_active_run(thread_id=thread_id, agent_id=thread.agent_id)


@router.post(
    "/{thread_id}/agent-runs/{run_id}/cancel",
    response_model=CancelAgentRunResponse,
)
async def cancel_thread_agent_run(
    thread_id: str,
    run_id: str,
    current_user: UserDTO = Depends(require_permission(Permissions.CHAT_ACCESS)),
    db: AsyncSession = Depends(get_db),
):
    """Cancel an in-flight agent run (user Stop). Idempotent when already cancelled."""
    from apps.tenant_app_service.chat.application.runs.cancel_flow import execute_cancel_agent_run

    cancelled = await execute_cancel_agent_run(
        db,
        current_user.tenant_id,
        thread_id=thread_id,
        run_id=run_id,
        user_id=current_user.id,
    )
    return CancelAgentRunResponse(run_id=cancelled.id, status="cancelled")


# ============================================================================
# Thread Artifact Link Operations
# ============================================================================


@router.get("/{thread_id}/artifacts", response_model=list[ArtifactResponse])
async def list_linked_artifacts(
    thread_id: str,
    artifact_type: str | None = Query(None, description="Filter by artifact type"),
    current_user: UserDTO = Depends(require_permission(Permissions.CHAT_ACCESS)),
    db: AsyncSession = Depends(get_db),
):
    """Get all artifacts linked to a thread.

    Users can call this API when entering a thread to load historical artifacts.

    Args:
        thread_id: Thread ID
        artifact_type: Optional type filter (dashboard, chart, report, etc.)
        current_user: Current authenticated user
        db: Database session

    Returns:
        List of artifacts linked to the thread

    Raises:
        ResourceNotFoundError: If thread not found
        AuthorizationError: If user doesn't have access to the thread
    """
    from apps.shared.artifact.repository import ArtifactRepository
    from apps.tenant_app_service.chat.infrastructure.persistence import ThreadRepository

    # Verify thread exists and user has access
    thread_repo = ThreadRepository(db)
    thread = await thread_repo.get_by_id(thread_id)
    if not thread:
        raise ResourceNotFoundError(f"Thread {thread_id} not found")
    _assert_user_owns_thread(thread, current_user)

    # Get artifacts
    artifact_repo = ArtifactRepository(db)
    artifacts = await artifact_repo.list_linked_artifacts(thread_id, artifact_type)

    logger.info(
        f"Fetched {len(artifacts)} artifacts for thread {thread_id}",
        extra={"thread_id": thread_id, "artifact_type": artifact_type, "count": len(artifacts)},
    )

    # Convert domain to response DTO
    return [
        ArtifactResponse(
            type="artifact",
            artifact_type=a.artifact_type,
            id=a.id,
            resource_id=a.resource_id,
            url=a.url,
            title=a.title or "Untitled",
            metadata=a.artifact_metadata,
            created_at=a.created_at,
            owner_username=a.owner_user.username if a.owner_user else None,
        )
        for a in artifacts
    ]


@router.delete("/{thread_id}/artifacts/{artifact_id}")
async def unlink_artifact_link(
    thread_id: str,
    artifact_id: int,
    current_user: UserDTO = Depends(require_permission(Permissions.CHAT_ACCESS)),
    db: AsyncSession = Depends(get_db),
):
    """Unlink an artifact from a thread.

    Note: This only removes the association, not the actual artifact resource (e.g., Dashboard).

    Args:
        thread_id: Thread ID
        artifact_id: Artifact ID
        current_user: Current authenticated user
        db: Database session

    Returns:
        Success message

    Raises:
        ResourceNotFoundError: If thread or artifact not found
        AuthorizationError: If user doesn't have access
    """
    from apps.shared.artifact.repository import ArtifactRepository
    from apps.tenant_app_service.chat.infrastructure.persistence import ThreadRepository

    # Verify thread exists and user has access
    thread_repo = ThreadRepository(db)
    thread = await thread_repo.get_by_id(thread_id)
    if not thread:
        raise ResourceNotFoundError(f"Thread {thread_id} not found")
    _assert_user_owns_thread(thread, current_user)

    artifact_repo = ArtifactRepository(db)
    success = await artifact_repo.unlink_by_id(artifact_id, thread_id)

    if not success:
        raise ResourceNotFoundError(f"Artifact {artifact_id} not found in thread")

    await db.commit()

    logger.info(
        f"Unlinked artifact {artifact_id} from thread {thread_id}",
        extra={"thread_id": thread_id, "artifact_id": artifact_id},
    )

    return {"message": "Artifact unlinked successfully"}
