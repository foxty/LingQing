"""In-run compact threshold from context window ratio and profile output reserve."""

from apps.tenant_app_service.agents.context.compact.in_run_budget import (
    DEFAULT_INPUT_BUDGET_RATIO,
    InRunSummaryBudget,
    parse_in_run_summary_budget,
    resolve_in_run_compact_threshold,
)
from apps.tenant_app_service.agents.context.assemble.transcript_split import effective_in_run_compact_threshold
from apps.shared.llm_providers.context_window import ContextLimits, resolve_context_limits


def test_default_ratio_when_memory_missing():
    budget = parse_in_run_summary_budget({"name": "x"})
    assert budget == InRunSummaryBudget()
    threshold = resolve_in_run_compact_threshold(context_window=128_000, budget=budget)
    assert threshold == int(128_000 * DEFAULT_INPUT_BUDGET_RATIO)


def test_fixed_budget_overrides_ratio():
    budget = InRunSummaryBudget(fixed_token_budget=24_000, input_budget_ratio=0.9)
    assert resolve_in_run_compact_threshold(context_window=128_000, budget=budget) == 24_000


def test_ratio_capped_at_context_window():
    budget = InRunSummaryBudget(input_budget_ratio=0.95)
    limits = resolve_context_limits({"context_window": 32_000})
    threshold = effective_in_run_compact_threshold(limits, budget=budget)
    assert threshold == min(int(32_000 * 0.95), 32_000)


def test_parse_yaml_fixed_and_ratio():
    cfg = {
        "memory": {
            "runtime": {
                "in_run_summary": {
                    "soft_token_budget": 10_000,
                    "input_budget_ratio": 0.5,
                }
            }
        }
    }
    budget = parse_in_run_summary_budget(cfg)
    assert budget.fixed_token_budget == 10_000
    assert budget.input_budget_ratio == 0.5