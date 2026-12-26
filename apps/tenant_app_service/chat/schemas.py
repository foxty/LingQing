"""DTOs for chat module."""

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, PrivateAttr

from apps.tenant_app_service.chat.dtos.content_parts import (
    MAX_CONTENT_PARTS,
    ContentPart,
    ContentPartInput,
    IngressPart,
    MediaPartInput,
)


class SimpleMessage(BaseModel):
    """Simple message model for chat requests (aligned with frontend).

    Only contains the essential fields that frontend needs to send.
    """

    role: Literal["human"]
    content: str
    content_parts: list[ContentPartInput] | None = Field(default=None, max_length=MAX_CONTENT_PARTS)
    _channel_media: list[IngressPart] = PrivateAttr(default_factory=list)

    @property
    def channel_media(self) -> list[IngressPart]:
        return self._channel_media

    @classmethod
    def from_channel_media(cls, content: str, parts: list[IngressPart]) -> "SimpleMessage":
        """Attach trusted imports without making failed-part metadata writable over HTTP."""
        message = cls(role="human", content=content)
        message._channel_media = [
            part
            for part in parts
            if isinstance(part, MediaPartInput) or (part.status == "failed" and part.media_id is None)
        ]
        return message


class AgentRunSummary(BaseModel):
    run_id: str
    agent_id: int
    invoke_index: int
    session_id: str
    status: str


class Message(BaseModel):
    """Message model with strict role validation.

    Roles use LangChain's standard naming: 'human', 'ai', 'tool', 'system'
    This avoids unnecessary type conversion between API and LangChain layers.
    """

    message_id: str | None = None
    role: Literal["human", "ai", "tool", "system"]
    content: str
    agent_id: int
    thread_id: str
    timestamp: str | None = None  # ISO 8601 format timestamp
    tool_calls: list[dict[str, Any]] | None = None  # For AI messages with tool calls
    tool_call_id: str | None = None  # For tool messages (results)
    session_id: str | None = None  # For linking to observability metrics
    additional_kwargs: dict[str, Any] | None = None  # Additional metadata (e.g., tool_metadata)
    message_metadata: dict[str, Any] | None = None  # Full message metadata
    content_parts: list[ContentPart] | None = None
    trigger_runs: list[AgentRunSummary] | None = Field(
        default=None,
        description="Runs spawned by this human message (history/timeline read projection)",
    )


class ChatRequest(BaseModel):
    """Chat request model."""

    tenant_id: int = Field(description="Tenant ID")
    agent_id: int = Field(description="Agent ID")
    message: SimpleMessage  # Use simple message type for requests
    thread_id: str | None = Field(None, description="Thread ID for conversation continuity")
    stream: bool = False
    selected_artifact_id: int | None = Field(
        None,
        description="Deprecated: use selected_artifact_ids. Single artifact record id.",
    )
    selected_artifact_ids: list[int] | None = Field(
        None,
        description="Artifact record ids from @mention (dashboard, report, app, etc.)",
    )
    thinking_effort: str | None = Field(
        default=None,
        description="Selected thinking_effort_options value from the agent model profile snapshot",
    )
    model_profile_id: int | None = Field(
        default=None,
        description="Optional workbench override for tenant LLM model profile (per turn)",
    )
    agent_ids: list[int] | None = Field(
        default=None,
        description="When set with agent-runs send API, agents to invoke for one human message",
    )
    run_id: str | None = Field(
        default=None,
        description="Existing agent run to execute (agent-runs mode stream continuation)",
    )


class ChatResponse(BaseModel):
    """Chat response model."""

    response: Message
    agent_id: int
    tenant_id: int


# ============ History DTOs ============


class ConversationHistoryResponse(BaseModel):
    """Conversation history response."""

    thread_id: str
    tenant_id: int
    agent_id: int
    user_id: int
    username: str
    total_rounds: int  # Number of complete user-assistant exchanges
    messages: list[Message]
    message_count: int  # Total messages in conversation
    next_before_created_at: str | None = None  # Cursor timestamp for older messages
    next_before_id: int | None = None  # Cursor DB id for older messages
    next_before_session_id: str | None = None  # Cursor session id for older sessions
    has_more: bool | None = None  # Whether more older messages exist


class ClearConversationResponse(BaseModel):
    """Clear conversation response."""

    message: str
    thread_id: str


# ============ Thread DTOs ============


class ThreadCreate(BaseModel):
    """Thread creation request."""

    agent_id: int = Field(..., description="Agent ID for this thread")
    title: str | None = Field(None, description="Optional thread title")
    first_message: str | None = Field(None, description="Optional first message to auto-generate title")


class ThreadUpdate(BaseModel):
    """Thread update request."""

    title: str = Field(..., description="New thread title")


class ThreadResponse(BaseModel):
    """Thread response."""

    model_config = ConfigDict(from_attributes=True)

    id: str = Field(..., description="Thread ID")
    tenant_id: int = Field(..., description="Tenant ID")
    user_id: int = Field(..., description="User ID")
    agent_id: int = Field(..., description="Agent ID")
    title: str | None = Field(None, description="Thread title")
    message_count: int = Field(..., description="Number of messages in thread")
    created_at: datetime = Field(..., description="Creation timestamp")
    updated_at: datetime = Field(..., description="Last update timestamp")


AgentRunStatusLiteral = Literal[
    "queued",
    "running",
    "awaiting_hitl",
    "completed",
    "failed",
    "cancelled",
]


class PendingHitlInfo(BaseModel):
    """Pending HITL approval metadata (when run is paused)."""

    proposal_id: str
    tool_name: str
    session_id: str | None = None


class CancelAgentRunResponse(BaseModel):
    """Result of cancelling an in-flight agent run."""

    run_id: str
    status: Literal["cancelled"] = "cancelled"


class ActiveRunResponse(BaseModel):
    """Executing run snapshot for polling (idle when ``run_id`` is null; HITL pause via ``pending_hitl``)."""

    run_id: str | None = None
    session_id: str | None = Field(
        None,
        description="Observability/metrics correlation id for this run",
    )
    run_status: AgentRunStatusLiteral | None = None
    pending_hitl: PendingHitlInfo | None = None


# ArtifactResponse is now owned by apps.shared.artifact.schemas.


class SendThreadMessageRequest(BaseModel):
    """Post a human message and optionally queue agent runs."""

    content: str
    content_parts: list[ContentPartInput] | None = Field(default=None, max_length=MAX_CONTENT_PARTS)
    agent_ids: list[int] | None = Field(
        default=None,
        description="Agents to run; empty or omitted for message-only",
    )


class SendThreadMessageResponse(BaseModel):
    message_id: str
    thread_id: str
    runs: list[AgentRunSummary]


class ThreadTimelineResponse(BaseModel):
    thread_id: str
    messages: list[Message]


class TriggerRunsResponse(BaseModel):
    trigger_message_id: str
    runs: list[AgentRunSummary]
