"""Derive and persist long-lived context (thread rollup, extraction).

Orchestrators live in :mod:`apps.tenant_app_service.chat` and
:mod:`apps.tenant_app_service.user_memory`; this subpackage holds shared policy constants.
"""

from apps.tenant_app_service.agents.context.derive.memory_budget import (
    THREAD_SUMMARY_MAX_TOKENS,
    THREAD_SUMMARY_MIN_AGED_PAIRS,
    THREAD_SUMMARY_TURN_FIELD_CHARS,
)

__all__ = [
    "THREAD_SUMMARY_MAX_TOKENS",
    "THREAD_SUMMARY_MIN_AGED_PAIRS",
    "THREAD_SUMMARY_TURN_FIELD_CHARS",
]
