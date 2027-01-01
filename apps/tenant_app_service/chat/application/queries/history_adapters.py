"""Adapters: main timeline + run rows → API Message DTOs for conversation history."""

from __future__ import annotations

from collections import defaultdict

from apps.shared.infra.db.models import AgentRunMessage
from apps.tenant_app_service.chat.domain import AgentRunDomain, ThreadMainMessageDomain
from apps.tenant_app_service.chat.dtos.content_parts import stored_content_parts
from apps.tenant_app_service.chat.schemas import AgentRunSummary, Message


def agent_run_to_summary(run: AgentRunDomain) -> AgentRunSummary:
    return AgentRunSummary(
        run_id=run.id,
        agent_id=run.agent_id,
        invoke_index=run.invoke_index,
        session_id=run.session_id,
        status=run.status,
    )


def group_runs_by_trigger(runs: list[AgentRunDomain]) -> dict[str, list[AgentRunDomain]]:
    grouped: dict[str, list[AgentRunDomain]] = defaultdict(list)
    for run in runs:
        grouped[run.trigger_message_id].append(run)
    for trigger_id in grouped:
        grouped[trigger_id].sort(key=lambda r: r.invoke_index)
    return dict(grouped)


def enrich_messages_with_trigger_runs(
    messages: list[Message],
    runs_by_trigger: dict[str, list[AgentRunDomain]],
) -> list[Message]:
    """Attach ``trigger_runs`` to humans and ``agent_run_status`` on promoted AI rows."""
    if not runs_by_trigger:
        return messages
    status_by_run_id = {run.id: run.status for runs in runs_by_trigger.values() for run in runs}
    enriched: list[Message] = []
    for message in messages:
        msg = message
        if message.role == "human" and message.message_id:
            runs = runs_by_trigger.get(message.message_id)
            if runs:
                msg = msg.model_copy(
                    update={"trigger_runs": [agent_run_to_summary(run) for run in runs]},
                )
        if msg.role == "ai":
            meta = dict(msg.message_metadata or {})
            run_id = meta.get("agent_run_id")
            if isinstance(run_id, str) and run_id in status_by_run_id:
                meta["agent_run_status"] = status_by_run_id[run_id]
                msg = msg.model_copy(update={"message_metadata": meta or None})
        enriched.append(msg)
    return enriched


def main_timeline_rows_to_api_messages(
    rows: list[ThreadMainMessageDomain],
    *,
    thread_id: str,
    default_agent_id: int,
) -> list[Message]:
    """Map main timeline domain rows to API messages (human + promoted AI only)."""
    return [
        main_timeline_row_to_api_message(row, thread_id=thread_id, default_agent_id=default_agent_id)
        for row in rows
        if row.type in ("human", "ai")
    ]


def main_timeline_row_to_api_message(
    row: ThreadMainMessageDomain,
    *,
    thread_id: str,
    default_agent_id: int,
) -> Message:
    meta = dict(row.message_metadata or {})
    if row.trigger_message_id:
        meta["trigger_message_id"] = row.trigger_message_id
    if row.invoke_index is not None:
        meta["invoke_index"] = row.invoke_index
    if row.agent_run_id:
        meta["agent_run_id"] = row.agent_run_id
    return Message(
        message_id=row.message_id,
        role=row.type,
        content=row.content,
        agent_id=row.agent_id or default_agent_id,
        thread_id=thread_id,
        timestamp=row.timestamp.isoformat() if row.timestamp else None,
        session_id=row.session_id,
        message_metadata=meta or None,
        content_parts=stored_content_parts(meta) if row.type == "human" else None,
    )


def agent_run_row_to_api_message(
    row: AgentRunMessage,
    *,
    thread_id: str,
    default_agent_id: int,
) -> Message:
    kwargs = row.additional_kwargs or {}
    tool_call_id = kwargs.get("tool_call_id") if row.type == "tool" else None
    return Message(
        message_id=row.message_id or str(row.id),
        role=row.type,
        content=row.content,
        agent_id=row.agent_id or default_agent_id,
        thread_id=thread_id,
        timestamp=row.timestamp.isoformat() if row.timestamp else None,
        tool_calls=row.tool_calls if row.type == "ai" else None,
        tool_call_id=tool_call_id,
        session_id=row.session_id,
        message_metadata=row.message_metadata,
        additional_kwargs=row.additional_kwargs,
    )
