"""Harness defaults for context load caps and prompt token budgets (no agent_config import)."""

from __future__ import annotations

from dataclasses import dataclass

DEFAULT_PROMPT_RUN_TAIL_MESSAGE_GROUPS = 50
DEFAULT_MAIN_TIMELINE_TURN_LIMIT = 4
DEFAULT_THREAD_PLAYBOOK_MAX_TOKENS = 500


@dataclass(frozen=True, slots=True)
class PromptLoadLimits:
    """Caps when loading thread context from chat (Layer A load path)."""

    main_timeline_turn_limit: int | None = None
    run_message_limit: int | None = None


def default_prompt_load_limits(*, main_timeline_turn_limit: int) -> PromptLoadLimits:
    """Harness default: agent main-line cap; full run transcript at load."""
    return PromptLoadLimits(
        main_timeline_turn_limit=main_timeline_turn_limit,
        run_message_limit=None,
    )
