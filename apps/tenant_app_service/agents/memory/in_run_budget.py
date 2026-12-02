"""Resolve in-run summary compact threshold from context window and agent budget."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

DEFAULT_INPUT_BUDGET_RATIO = 0.75
MIN_INPUT_BUDGET_RATIO = 0.05
MAX_INPUT_BUDGET_RATIO = 1.0

__all__ = [
    "DEFAULT_INPUT_BUDGET_RATIO",
    "InRunSummaryBudget",
    "parse_in_run_summary_budget",
    "resolve_in_run_compact_threshold",
]


@dataclass(frozen=True, slots=True)
class InRunSummaryBudget:
    """Per-agent in-run compact gate: fixed tokens override ratio."""

    fixed_token_budget: int | None = None
    input_budget_ratio: float | None = None


def parse_in_run_summary_budget(agent_config: dict[str, Any]) -> InRunSummaryBudget:
    """Read ``memory.runtime.in_run_summary`` from a loaded agent document."""
    memory = agent_config.get("memory") or {}
    runtime = memory.get("runtime") if isinstance(memory, dict) else {}
    if not isinstance(runtime, dict):
        return InRunSummaryBudget()
    in_run = runtime.get("in_run_summary")
    if not isinstance(in_run, dict):
        return InRunSummaryBudget()

    fixed: int | None = None
    raw_fixed = in_run.get("soft_token_budget")
    if raw_fixed is not None:
        try:
            parsed = int(raw_fixed)
            if parsed > 0:
                fixed = parsed
        except (TypeError, ValueError):
            pass

    ratio: float | None = None
    raw_ratio = in_run.get("input_budget_ratio")
    if raw_ratio is not None:
        try:
            parsed_ratio = float(raw_ratio)
            if parsed_ratio > 0:
                ratio = parsed_ratio
        except (TypeError, ValueError):
            pass

    return InRunSummaryBudget(fixed_token_budget=fixed, input_budget_ratio=ratio)


def _clamp_ratio(ratio: float) -> float:
    return max(MIN_INPUT_BUDGET_RATIO, min(MAX_INPUT_BUDGET_RATIO, ratio))


def resolve_in_run_compact_threshold(
    *,
    context_window: int,
    budget: InRunSummaryBudget,
) -> int:
    """Token estimate above which in-run compact is considered.

    Fixed budget wins; otherwise ``input_budget_ratio`` (default 0.75) × context window,
    capped at ``context_window``.
    """
    window = max(1, context_window)
    if budget.fixed_token_budget is not None:
        trigger = budget.fixed_token_budget
    else:
        ratio = (
            budget.input_budget_ratio
            if budget.input_budget_ratio is not None
            else DEFAULT_INPUT_BUDGET_RATIO
        )
        trigger = int(window * _clamp_ratio(ratio))
    return min(max(trigger, 1), window)