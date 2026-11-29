"""Resolved context limits from profile params (v0.1 contract).

Thread roll-up uses separate pair-batch caps in ``memory_budget``; only in-run compact
reads ``ContextLimits`` today.
"""

from __future__ import annotations

from dataclasses import dataclass

from apps.shared.llm_providers.context_window import ModelProfileParams, context_window_tokens

MODEL_OUTPUT_HEADROOM_TOKENS = 4_096

__all__ = [
    "MODEL_OUTPUT_HEADROOM_TOKENS",
    "ContextLimits",
    "resolve_context_limits",
]


@dataclass(frozen=True, slots=True)
class ContextLimits:
    """Derived from ``llm_model_profiles.params`` (and catalog default when missing)."""

    context_window: int
    in_run_compact_threshold: int


def resolve_context_limits(profile_params: ModelProfileParams | None = None) -> ContextLimits:
    """Build limits used before each agent LLM call (in-run compact threshold).

    Args:
        profile_params: Resolved ``LLMModelProfile.params`` (same dict as ``ResolvedModelConfig.params``).
            Only ``context_window`` is read today; ``None`` uses the platform default (128K).
    """
    window = context_window_tokens(profile_params)
    return ContextLimits(
        context_window=window,
        in_run_compact_threshold=window - MODEL_OUTPUT_HEADROOM_TOKENS,
    )