"""Split merged prompt messages into pinned (Layer A) and run transcript (Layer B).

Shared by :mod:`prompt_context` (per-LLM-call shaping) and
:mod:`agent_run_summary_service` (in-run summary splice). Kept separate from the builder
so compact does not import :class:`PromptContextBuilder`.
"""

from __future__ import annotations

from langchain_core.messages import BaseMessage, HumanMessage, SystemMessage

from apps.shared.infra.logging import get_logger
from apps.shared.llm_providers.context_limits import ContextLimits

logger = get_logger(__name__)

_RUN_SUMMARY_TYPE = "agent_run_summary"


def is_in_run_summary_message(message: BaseMessage) -> bool:
    return isinstance(message, SystemMessage) and (message.additional_kwargs or {}).get(
        "summary_type"
    ) == _RUN_SUMMARY_TYPE


def _last_human_index(messages: list[BaseMessage]) -> int:
    index = -1
    for position, message in enumerate(messages):
        if isinstance(message, HumanMessage):
            index = position
    return index


def split_at_last_human(messages: list[BaseMessage]) -> tuple[list[BaseMessage], list[BaseMessage]]:
    """Fallback: pinned slice through last human; run transcript after it (excl. in-run summary row)."""
    last_human = _last_human_index(messages)
    if last_human < 0:
        pinned: list[BaseMessage] = []
        run_transcript = list(messages)
    else:
        pinned = list(messages[: last_human + 1])
        run_transcript = list(messages[last_human + 1 :])
    run_transcript = [message for message in run_transcript if not is_in_run_summary_message(message)]
    return pinned, run_transcript


def split_pinned_and_run_transcript(
    messages: list[BaseMessage],
    *,
    trigger_message_id: str | None = None,
) -> tuple[list[BaseMessage], list[BaseMessage]]:
    """Layer A (thread summary + main + trigger human) and Layer B (this run's rows).

    Falls back to ``split_at_last_human`` when ``trigger_message_id`` is missing or not found.
    """
    if trigger_message_id:
        for index, message in enumerate(messages):
            if isinstance(message, HumanMessage) and message.id == trigger_message_id:
                pinned = list(messages[: index + 1])
                run_transcript = [
                    item for item in messages[index + 1 :] if not is_in_run_summary_message(item)
                ]
                return pinned, run_transcript
        logger.warning(
            "trigger_message_id=%s not found in prompt; using last-human split",
            trigger_message_id,
        )
    return split_at_last_human(messages)


def effective_in_run_compact_threshold(
    limits: ContextLimits,
    *,
    soft_token_budget: int | None,
) -> int:
    """Hard profile threshold, optionally capped by a lower soft budget."""
    if soft_token_budget is None or soft_token_budget <= 0:
        return limits.in_run_compact_threshold
    return min(limits.in_run_compact_threshold, soft_token_budget)