"""Thread rollup policy constants (derive path). In-run limits: ``context.compact`` / shared LLM context_window."""

from __future__ import annotations

# Shared input budget for RollupMemoryExtractor user prompts.
# ``estimate_prompt_tokens`` under-counts vs provider billing for structured mini-agents (~1.4–1.8×).
MEMORY_EXTRACTION_MAX_INPUT_TOKENS = 8_500
THREAD_SUMMARY_MAX_TOKENS = 2_000
# Bound each aged-out turn field before it is sent to the thread summarizer.
THREAD_SUMMARY_TURN_FIELD_CHARS = 4_000
# Fold at least this many aged-out closed turns in one LLM call unless summary is over max.
THREAD_SUMMARY_MIN_AGED_TURNS = 4
# Alias for legacy tests/docs during rename.
THREAD_SUMMARY_MIN_AGED_PAIRS = THREAD_SUMMARY_MIN_AGED_TURNS
# Roll up early when aged-out turn evidence exceeds this estimated token count.
THREAD_SUMMARY_EVIDENCE_TOKEN_BUDGET = 6_000

__all__ = [
    "MEMORY_EXTRACTION_MAX_INPUT_TOKENS",
    "THREAD_SUMMARY_EVIDENCE_TOKEN_BUDGET",
    "THREAD_SUMMARY_MAX_TOKENS",
    "THREAD_SUMMARY_MIN_AGED_PAIRS",
    "THREAD_SUMMARY_MIN_AGED_TURNS",
    "THREAD_SUMMARY_TURN_FIELD_CHARS",
]
