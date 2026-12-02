"""Unit tests for ContextLimits (see ``context_window.resolve_context_limits``)."""

from apps.shared.llm_providers.context_window import (
    DEFAULT_CONTEXT_WINDOW_TOKENS,
    resolve_context_limits,
)


def test_resolve_context_limits_default_when_params_missing():
    limits = resolve_context_limits()
    assert limits.context_window == DEFAULT_CONTEXT_WINDOW_TOKENS


def test_resolve_context_limits_reads_context_window_from_profile():
    limits = resolve_context_limits({"temperature": 0.7, "context_window": 64_000})
    assert limits.context_window == 64_000