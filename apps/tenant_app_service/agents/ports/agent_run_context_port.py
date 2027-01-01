"""Chat-owned persistence port: load thread history, persist run rows, in-run summary CRUD.

**Not** LLM prompt shaping — that is :class:`~apps.tenant_app_service.agents.ports.prompt_context_port.PromptContextPort`
(harness). Context I/O is implemented by ``ChatAgentRunPort`` (``app_db_session()`` per call).

Composed into :class:`AgentRunPort` with lifecycle and HITL.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol
from uuid import UUID

from langchain_core.messages import BaseMessage
from langchain_core.runnables import RunnableConfig

from apps.shared.media_processing.chat_manifest import MediaManifestEntry
from apps.tenant_app_service.agents.context.assemble.defaults import PromptLoadLimits
from apps.tenant_app_service.agents.context.compact.in_run_compact_meta import InRunCompactEvent
from apps.tenant_app_service.agents.ports.run_scope import AgentRunScope
from apps.tenant_app_service.agents.ports.trigger_media import TriggerMediaReference


@dataclass(frozen=True, slots=True)
class RunSummaryRecord:
    summary_text: str
    cutoff_message_id: str | None


class AgentRunContextPort(Protocol):
    """Chat-owned: load/persist run transcript and in-run summary rows."""

    async def load_thread_media_references(self, scope: AgentRunScope, *, user_id: int) -> list[TriggerMediaReference]:
        """Return ready media IDs/kinds for ``user_id`` in the run's thread (pinned sends only)."""

    async def load_trigger_ingress_media_parts(
        self,
        scope: AgentRunScope,
        *,
        trigger_message_id: str,
        user_id: int,
    ) -> list[MediaManifestEntry]:
        """Media parts stored on the trigger human row (``message_metadata.content_parts``)."""

    async def project_audio_transcript(
        self, *, tenant_id: int, user_id: int, thread_id: str, message_id: str, media_id: UUID, transcript: str
    ) -> None:
        """Project the parsed transcript into the authorized message's history metadata."""

    async def load_prompt_context(
        self,
        scope: AgentRunScope,
        *,
        load_limits: PromptLoadLimits | None = None,
    ) -> list[BaseMessage]:
        """Thread summary, main-line tail, and this run's messages for graph merge."""

    async def persist_run_messages(
        self,
        scope: AgentRunScope,
        messages: list[BaseMessage],
        config: RunnableConfig,
        *,
        deduplicate: bool = True,
    ) -> None:
        """Save LangChain messages to ``agent_run_messages`` for this run."""

    async def get_in_run_summary(self, tenant_id: int, run_id: str) -> RunSummaryRecord | None: ...

    async def upsert_in_run_summary(
        self,
        *,
        tenant_id: int,
        thread_id: str,
        run_id: str,
        summary_text: str,
        cutoff_message_id: str | None,
        through_agent_run_message_id: int | None,
        compact_event: InRunCompactEvent | None = None,
    ) -> None: ...

    async def resolve_run_message_db_id(self, message_id: str, run_id: str) -> int | None: ...

    async def hydrate_prompt_messages(
        self,
        messages: list[BaseMessage],
        *,
        tenant_id: int,
    ) -> list[BaseMessage]:
        """Apply read-time HITL resolution before prompt merge."""

    async def generate_in_run_summary(
        self,
        *,
        tenant_id: int,
        thread_id: str,
        run_id: str,
        previous_summary: str | None,
        prefix_text: str,
    ) -> str | None:
        """LLM text for the in-run summary row (older run transcript only, not the latest tool round)."""
