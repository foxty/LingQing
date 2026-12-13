"""Thread rollup policy constants (derive path). In-run limits: ``context.compact`` / shared LLM context_window."""

from __future__ import annotations

# Total estimated input, including the extractor's instructions and response schema.
MEMORY_EXTRACTION_MAX_INPUT_TOKENS = 12_000
THREAD_SUMMARY_MAX_TOKENS = 2_000
# Bound each aged-out turn field before it is sent to the thread summarizer.
THREAD_SUMMARY_TURN_FIELD_CHARS = 4_000
# Fold at least this many aged-out pair turns in one LLM call unless summary is over max.
THREAD_SUMMARY_MIN_AGED_PAIRS = 2

__all__ = [
    "MEMORY_EXTRACTION_MAX_INPUT_TOKENS",
    "THREAD_SUMMARY_MAX_TOKENS",
    "THREAD_SUMMARY_MIN_AGED_PAIRS",
    "THREAD_SUMMARY_TURN_FIELD_CHARS",
]
