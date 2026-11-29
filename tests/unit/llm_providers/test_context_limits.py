"""Unit tests for ContextLimits contract."""

from apps.shared.llm_providers.context_limits import (
    MODEL_OUTPUT_HEADROOM_TOKENS,
    resolve_context_limits,
)
from apps.shared.llm_providers.context_window import DEFAULT_CONTEXT_WINDOW_TOKENS


def test_resolve_context_limits_default_when_params_missing():
    limits = resolve_context_limits()
    assert limits.context_window == DEFAULT_CONTEXT_WINDOW_TOKENS
    assert limits.in_run_compact_threshold == DEFAULT_CONTEXT_WINDOW_TOKENS - MODEL_OUTPUT_HEADROOM_TOKENS


def test_resolve_context_limits_ignores_unrelated_profile_fields():
    limits = resolve_context_limits({"temperature": 0.7, "context_window": 64_000})
    assert limits.context_window == 64_000
    assert limits.in_run_compact_threshold == 64_000 - MODEL_OUTPUT_HEADROOM_TOKENS