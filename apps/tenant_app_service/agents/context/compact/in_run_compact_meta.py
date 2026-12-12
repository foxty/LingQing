"""Build and merge ``compact_meta`` JSON on ``agent_run_summaries`` rows."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import TypedDict

_HISTORY_MAX = 10


class InRunCompactEvent(TypedDict):
    at: str
    trigger_tokens: int
    threshold_tokens: int
    soft_token_budget: int | None
    prefix_message_count: int
    prefix_chars: int
    summary_chars: int
    tokens_after_estimated: int
    tokens_saved_estimated: int
    cutoff_message_id: str
    through_agent_run_message_id: int | None
    summarizer_duration_ms: float


class InRunCompactManifest(TypedDict):
    compact_count: int
    last: InRunCompactEvent
    history: list[InRunCompactEvent]


__all__ = [
    "InRunCompactEvent",
    "InRunCompactManifest",
    "build_compact_event",
    "merge_compact_meta",
]


def build_compact_event(
    *,
    trigger_tokens: int,
    threshold_tokens: int,
    soft_token_budget: int | None,
    prefix_message_count: int,
    prefix_chars: int,
    summary_chars: int,
    tokens_after_estimated: int,
    cutoff_message_id: str,
    through_agent_run_message_id: int | None,
    summarizer_duration_ms: float,
) -> InRunCompactEvent:
    saved = max(0, trigger_tokens - tokens_after_estimated)
    return InRunCompactEvent(
        at=datetime.now(UTC).isoformat(),
        trigger_tokens=trigger_tokens,
        threshold_tokens=threshold_tokens,
        soft_token_budget=soft_token_budget,
        prefix_message_count=prefix_message_count,
        prefix_chars=prefix_chars,
        summary_chars=summary_chars,
        tokens_after_estimated=tokens_after_estimated,
        tokens_saved_estimated=saved,
        cutoff_message_id=cutoff_message_id,
        through_agent_run_message_id=through_agent_run_message_id,
        summarizer_duration_ms=round(summarizer_duration_ms, 2),
    )


def merge_compact_meta(
    existing_meta: InRunCompactManifest | None,
    event: InRunCompactEvent,
) -> InRunCompactManifest:
    """Append one compact event; keep rolling ``history`` and ``compact_count``."""
    prior_count = existing_meta["compact_count"] if existing_meta is not None else 0
    count = prior_count + 1
    history: list[InRunCompactEvent] = list(existing_meta["history"]) if existing_meta is not None else []
    history.append(event)
    if len(history) > _HISTORY_MAX:
        history = history[-_HISTORY_MAX:]
    return InRunCompactManifest(compact_count=count, last=event, history=history)
