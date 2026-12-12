"""In-run summary: compress the current run's older prefix only when the prompt is over budget."""

import time

from langchain_core.messages import AIMessage, BaseMessage, SystemMessage
from langchain_core.tools import BaseTool
from sqlalchemy.ext.asyncio import AsyncSession

from apps.shared.infra.logging import get_logger
from apps.shared.llm_providers.context_window import ContextLimits, resolve_context_limits
from apps.shared.llm_providers.service import LLMProviderConfigService
from apps.tenant_app_service.agents.context.assemble.transcript_split import (
    effective_in_run_compact_threshold,
    split_pinned_and_run_transcript,
)
from apps.tenant_app_service.agents.context.compact.in_run_budget import InRunSummaryBudget
from apps.tenant_app_service.agents.context.compact.in_run_compact_meta import build_compact_event
from apps.tenant_app_service.agents.ports.agent_run_port import AgentRunPort
from apps.tenant_app_service.agents.token_counter import count_tokens

logger = get_logger(__name__)

_SUMMARY_TYPE = "agent_run_summary"
_FIELD_CHARS = 4_000

__all__ = [
    "compact_prepared_messages",
    "effective_in_run_compact_threshold",
    "older_tool_round_prefix",
    "splice_run_summary",
]


def older_tool_round_prefix(run_messages: list[BaseMessage]) -> tuple[list[BaseMessage], list[BaseMessage]]:
    """Split a run transcript so the latest tool round stays verbatim.

    Returns ``(prefix, tail)``. ``prefix`` is empty when there is no older tool round.
    """
    last_round_start: int | None = None
    for index, message in enumerate(run_messages):
        if isinstance(message, AIMessage) and message.tool_calls:
            last_round_start = index
    if last_round_start is None or last_round_start == 0:
        return [], list(run_messages)
    return list(run_messages[:last_round_start]), list(run_messages[last_round_start:])


def splice_run_summary(
    messages: list[BaseMessage],
    *,
    summary_text: str,
    cutoff_message_id: str | None,
    trigger_message_id: str | None = None,
) -> list[BaseMessage]:
    """Insert the in-run summary after the trigger human and drop the summarized prefix."""
    pinned, run_transcript = split_pinned_and_run_transcript(
        messages,
        trigger_message_id=trigger_message_id,
    )
    if cutoff_message_id:
        cutoff_index = None
        for index, message in enumerate(run_transcript):
            if message.id == cutoff_message_id:
                cutoff_index = index
                break
        if cutoff_index is not None:
            run_transcript = run_transcript[cutoff_index + 1 :]
    summary = SystemMessage(
        content=f"# Current run summary\n\n{summary_text}",
        additional_kwargs={"summary_type": _SUMMARY_TYPE},
    )
    return pinned + [summary] + run_transcript


def format_prefix_for_summarizer(messages: list[BaseMessage]) -> str:
    """Serialize older run messages into plain text for ``generate_in_run_summary``."""
    lines: list[str] = []
    for message in messages:
        content = message.content if isinstance(message.content, str) else str(message.content)
        if len(content) > _FIELD_CHARS:
            content = content[:_FIELD_CHARS] + "..."
        role = message.type if hasattr(message, "type") else "message"
        if isinstance(message, AIMessage) and message.tool_calls:
            names = [call.get("name", "tool") for call in message.tool_calls if isinstance(call, dict)]
            if names:
                content = f"{content} [tools: {', '.join(names)}]"
        lines.append(f"{role}: {content}")
    return "\n".join(lines)


async def _context_limits_for_profile(
    db: AsyncSession,
    tenant_id: int,
    model_profile_id: int | None,
) -> ContextLimits:
    if model_profile_id is None:
        return resolve_context_limits()
    resolved = await LLMProviderConfigService(tenant_id, db).resolve_for_agent(model_profile_id, mini=False)
    return resolve_context_limits(resolved.params)


async def compact_prepared_messages(
    messages: list[BaseMessage],
    *,
    db: AsyncSession,
    tenant_id: int,
    thread_id: str,
    run_id: str,
    tools: list[BaseTool] | None = None,
    agent_run_port: AgentRunPort | None = None,
    model_profile_id: int | None = None,
    context_limits: ContextLimits | None = None,
    trigger_message_id: str | None = None,
    in_run_summary_budget: InRunSummaryBudget | None = None,
) -> list[BaseMessage]:
    """Apply an existing in-run summary, and extend it when the prompt is still over budget.

    The latest tool round is left intact. A summarizer failure keeps the already spliced view.
    """
    if agent_run_port is None:
        return messages
    context_port = agent_run_port
    try:
        existing = await context_port.get_in_run_summary(tenant_id, run_id)
        view = list(messages)
        if existing is not None:
            view = splice_run_summary(
                view,
                summary_text=existing.summary_text,
                cutoff_message_id=existing.cutoff_message_id,
                trigger_message_id=trigger_message_id,
            )
        budget = in_run_summary_budget or InRunSummaryBudget()
        if context_limits is not None:
            limits = context_limits
        else:
            limits = await _context_limits_for_profile(db, tenant_id, model_profile_id)
        threshold = effective_in_run_compact_threshold(limits, budget=budget)
        trigger_tokens = count_tokens(view, tools=tools)
        if trigger_tokens <= threshold:
            if existing is not None:
                logger.info(
                    "In-run summary reuse run_id=%s tokens=%s threshold=%s summary_chars=%s",
                    run_id,
                    trigger_tokens,
                    threshold,
                    len(existing.summary_text),
                )
            return view

        pinned, run_transcript = split_pinned_and_run_transcript(
            view,
            trigger_message_id=trigger_message_id,
        )
        prefix, _tail = older_tool_round_prefix(run_transcript)
        if not prefix or prefix[-1].id is None:
            logger.info(
                "In-run summary skip run_id=%s reason=no_older_tool_round tokens=%s threshold=%s",
                run_id,
                trigger_tokens,
                threshold,
            )
            return view

        previous = existing.summary_text if existing is not None else None
        prefix_text = format_prefix_for_summarizer(prefix)
        started = time.perf_counter()
        summary_text = await agent_run_port.generate_in_run_summary(
            tenant_id=tenant_id,
            thread_id=thread_id,
            run_id=run_id,
            previous_summary=previous,
            prefix_text=prefix_text,
        )
        summarizer_duration_ms = (time.perf_counter() - started) * 1000.0
        if not summary_text:
            logger.info(
                "In-run summary skip run_id=%s reason=summarizer_empty tokens=%s prefix_msgs=%s duration_ms=%.1f",
                run_id,
                trigger_tokens,
                len(prefix),
                summarizer_duration_ms,
            )
            return view

        cutoff_message_id = str(prefix[-1].id)
        through_id = await context_port.resolve_run_message_db_id(cutoff_message_id, run_id)
        spliced = splice_run_summary(
            messages,
            summary_text=summary_text,
            cutoff_message_id=cutoff_message_id,
            trigger_message_id=trigger_message_id,
        )
        tokens_after = count_tokens(spliced, tools=tools)
        compact_event = build_compact_event(
            trigger_tokens=trigger_tokens,
            threshold_tokens=threshold,
            soft_token_budget=threshold,
            prefix_message_count=len(prefix),
            prefix_chars=len(prefix_text),
            summary_chars=len(summary_text),
            tokens_after_estimated=tokens_after,
            cutoff_message_id=cutoff_message_id,
            through_agent_run_message_id=through_id,
            summarizer_duration_ms=summarizer_duration_ms,
        )
        logger.info(
            "In-run summary applied run_id=%s tokens=%s->%s "
            "prefix_msgs=%s summary_chars=%s cutoff=%s through_db_id=%s duration_ms=%.1f",
            run_id,
            trigger_tokens,
            tokens_after,
            len(prefix),
            len(summary_text),
            cutoff_message_id,
            through_id,
            summarizer_duration_ms,
        )
        await context_port.upsert_in_run_summary(
            tenant_id=tenant_id,
            thread_id=thread_id,
            run_id=run_id,
            summary_text=summary_text,
            cutoff_message_id=cutoff_message_id,
            through_agent_run_message_id=through_id,
            compact_event=compact_event,
        )
        return spliced
    except Exception as exc:
        logger.warning("In-run summary skipped for run %s: %s", run_id, exc, exc_info=True)
        return messages
