"""Mini-agent retry predicates (transport vs structured output).

Where retries belong (one mechanism, three lanes):

1. ``apps.shared.common.async_retry`` — generic ``retry_async*`` only; no LLM semantics.
2. ``MiniAgentExecutor.execute`` — **transport** lane: same prompt/messages, retry on
   ``is_transient_llm_error`` with backoff (429/503/timeouts).
3. ``MiniAgentService`` capability methods (e.g. ``extract_rollup_memory``) — **input backoff**
   lane: rebuild/shrink the user prompt, then call the executor again on
   ``is_length_limit_error``. The executor cannot do this — it does not own prompt packing.
4. ``ThreadMemoryRollupManager`` — **no** LLM retries; one attempt per rollup trigger, DB
   rollback on failure (next closed turn can try again).

Do not add a third retry loop inside the rollup manager or inside ``fit_rollup_memory_prompt``.
"""

from __future__ import annotations

from apps.shared.common.async_retry import exception_matches

_LENGTH_LIMIT_MARKERS = ("lengthfinishreasonerror", "length limit was reached")

_TRANSIENT_LLM_MARKERS = (
    "429",
    "503",
    "504",
    "timeout",
    "rate limit",
    "too many requests",
    "service unavailable",
    "gateway timeout",
)


def is_length_limit_error(exc: BaseException) -> bool:
    return exception_matches(exc, type_names=_LENGTH_LIMIT_MARKERS, message_substrings=_LENGTH_LIMIT_MARKERS)


def is_transient_llm_error(exc: BaseException) -> bool:
    return exception_matches(exc, message_substrings=_TRANSIENT_LLM_MARKERS)
