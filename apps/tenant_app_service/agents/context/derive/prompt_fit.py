"""Shared token budgeting helpers for memory extraction user prompts."""

from __future__ import annotations

from collections.abc import Callable
from typing import TypeVar

from pydantic import BaseModel

from apps.shared.common.token_estimate import CHARS_PER_TOKEN
from apps.shared.infra.llm.token_counter import estimate_prompt_tokens

TRUNCATION_SUFFIX = "\n...[truncated for extraction budget]..."
NONE_PLACEHOLDER = "(none)"
MIN_SHRINK_BLOCK_CHARS = 48

DraftT = TypeVar("DraftT")


def prior_text(text: str | None) -> str:
    return text if text and text.strip() else NONE_PLACEHOLDER


def chop_text(text: str, max_chars: int) -> str:
    if len(text) <= max_chars:
        return text
    if max_chars <= len(TRUNCATION_SUFFIX):
        return text[:max_chars]
    keep = max_chars - len(TRUNCATION_SUFFIX)
    return f"{text[:keep]}{TRUNCATION_SUFFIX}"


class PromptTokenBudget:
    """Estimate and check a stateless mini-agent user body against the input token cap."""

    def __init__(
        self,
        *,
        system_prompt: str,
        response_format: type[BaseModel] | None,
        max_input_tokens: int,
    ) -> None:
        self.system_prompt = system_prompt
        self.response_format = response_format
        self.max_input_tokens = max_input_tokens

    def estimate_user_body(self, user_body: str) -> int:
        return estimate_prompt_tokens(self.system_prompt, user_body, self.response_format)

    def fits_user_body(self, user_body: str) -> bool:
        return self.estimate_user_body(user_body) <= self.max_input_tokens

    def remaining_turn_char_budget(self, user_body: str, *, reserve_chars: int = 0) -> int:
        spare = self.max_input_tokens - self.estimate_user_body(user_body)
        return max(0, int(spare * CHARS_PER_TOKEN) - reserve_chars)


def shrink_text_until(
    block: str,
    *,
    fits: Callable[[str], bool],
    empty_block: str,
    min_chars: int = MIN_SHRINK_BLOCK_CHARS,
) -> str:
    """Halve ``block`` until ``fits`` returns true or ``empty_block`` is used."""
    current = block
    while not fits(current):
        if len(current) <= min_chars or current == empty_block:
            return empty_block
        current = chop_text(current, max(min_chars, len(current) // 2))
    return current


def greedy_pack_turn_blocks(
    packed: list[str],
    aged_out_turns: list[str],
    *,
    fits_with_blocks: Callable[[list[str]], bool],
    remaining_turn_chars: Callable[[], int],
    append_partial_when_packed: bool,
) -> None:
    """Append a leading prefix of ``aged_out_turns`` into ``packed`` under the token budget.

    When ``append_partial_when_packed`` is false, stop without adding a turn once ``packed`` is
    non-empty and the next full block does not fit. Otherwise chop the overflowing block once.
    """
    for block in aged_out_turns:
        if fits_with_blocks([*packed, block]):
            packed.append(block)
            continue
        if packed and not append_partial_when_packed:
            break
        room = remaining_turn_chars()
        packed.append(chop_text(block, room) if room > 0 else "(empty)")
        break
