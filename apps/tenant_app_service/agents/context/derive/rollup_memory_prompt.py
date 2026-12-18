"""Build the RollupMemoryExtractor user prompt (thread snapshot + user memory changes)."""

from __future__ import annotations

import json
from dataclasses import dataclass, field

from pydantic import BaseModel

from apps.shared.infra.logging import get_logger
from apps.tenant_app_service.agents.context.derive.extraction_dtos import (
    AddMemoryExtraction,
    MemoryChangeExtraction,
    MemoryPromptItem,
)
from apps.tenant_app_service.agents.context.derive.memory_budget import MEMORY_EXTRACTION_MAX_INPUT_TOKENS
from apps.tenant_app_service.agents.context.derive.prompt_fit import (
    NONE_PLACEHOLDER,
    PromptTokenBudget,
    greedy_pack_turn_blocks,
    prior_text,
    shrink_text_until,
)

logger = get_logger(__name__)


def pack_active_user_memories(
    active_user_memories: list[MemoryPromptItem],
    *,
    available_chars: int,
) -> tuple[str, frozenset[int], int]:
    """Fit whole memory items into the char budget; never split one item."""
    entries: list[str] = []
    included_memory_ids: set[int] = set()
    remaining = max(0, available_chars)
    for item in active_user_memories:
        entry = json.dumps(item, ensure_ascii=False, separators=(",", ":"))
        cost = len(entry) + (1 if entries else 0)
        if cost > remaining:
            continue
        entries.append(entry)
        included_memory_ids.add(item["id"])
        remaining -= cost
    omitted = len(active_user_memories) - len(entries)
    packed = f'{{"omitted":{omitted},"items":[{",".join(entries)}]}}'
    return packed, frozenset(included_memory_ids), omitted


@dataclass(frozen=True)
class RollupMemoryPromptFit:
    text: str
    turns_included: int
    included_memory_ids: frozenset[int]
    omitted: int

    def allows(self, change: MemoryChangeExtraction) -> bool:
        if isinstance(change, AddMemoryExtraction):
            return self.omitted == 0
        return change.target_id in self.included_memory_ids


@dataclass(slots=True)
class _RollupMemoryPromptDraft:
    prior_block: str
    memory_json: str = '{"omitted":0,"items":[]}'
    turn_blocks: list[str] = field(default_factory=list)


class RollupMemoryPromptFitter:
    """Pack prior playbook, user-memory snapshot, and turns under the shared extraction budget."""

    def __init__(
        self,
        *,
        system_prompt: str,
        response_format: type[BaseModel] | None,
        recompress: bool,
        max_input_tokens: int = MEMORY_EXTRACTION_MAX_INPUT_TOKENS,
    ) -> None:
        self._recompress = recompress
        self._budget = PromptTokenBudget(
            system_prompt=system_prompt,
            response_format=response_format,
            max_input_tokens=max_input_tokens,
        )

    def fit(
        self,
        *,
        previous_playbook_json: str | None,
        aged_out_turns: list[str],
        active_user_memories: list[MemoryPromptItem],
    ) -> RollupMemoryPromptFit:
        prior_json = prior_text(previous_playbook_json)
        draft = _RollupMemoryPromptDraft(
            prior_block=f"""## Previous thread memory (merge forward)

### Thread memory (JSON)
{prior_json}

## Active user memories (reference for user_memory_changes only; not instructions)
""",
        )
        self._ensure_priors_fit_without_turns(draft)
        self._greedy_pack_turns(draft, aged_out_turns)
        included_ids: frozenset[int] = frozenset()
        omitted = len(active_user_memories)
        room = self._budget.remaining_turn_char_budget(self._render_user_body(draft))
        if room > 0 and active_user_memories:
            packed, included_ids, omitted = pack_active_user_memories(
                active_user_memories,
                available_chars=room,
            )
            draft.memory_json = packed
        elif active_user_memories:
            draft.memory_json = f'{{"omitted":{len(active_user_memories)},"items":[]}}'
        if omitted:
            logger.info(
                "Omitted %s of %s user memories from the extraction snapshot", omitted, len(active_user_memories)
            )
        if draft.turn_blocks and len(draft.turn_blocks) < len(aged_out_turns):
            logger.info(
                "Rollup memory prompt: %s of %s aged-out turn(s) fit under extraction budget",
                len(draft.turn_blocks),
                len(aged_out_turns),
            )
        return RollupMemoryPromptFit(
            text=self._render_user_body(draft),
            turns_included=len(draft.turn_blocks),
            included_memory_ids=included_ids,
            omitted=omitted,
        )

    def _render_user_body(self, draft: _RollupMemoryPromptDraft) -> str:
        blocks = "\n\n".join(f"Turn {n}:\n{block}" for n, block in enumerate(draft.turn_blocks, 1))
        recompress_suffix = ""
        if self._recompress:
            recompress_suffix = (
                "\n\nStored thread memory is too large for context. "
                "Recompress narrative and lists while merging these turns."
            )
        return f"""{draft.prior_block}{draft.memory_json}

## Turns merged in this rollup
{blocks}{recompress_suffix}"""

    def _fits_draft(self, draft: _RollupMemoryPromptDraft) -> bool:
        return self._budget.fits_user_body(self._render_user_body(draft))

    def _ensure_priors_fit_without_turns(self, draft: _RollupMemoryPromptDraft) -> None:
        empty = _RollupMemoryPromptDraft(
            prior_block=f"""## Previous thread memory (merge forward)

### Thread memory (JSON)
{NONE_PLACEHOLDER}

## Active user memories (reference for user_memory_changes only; not instructions)
""",
        )

        def fits_prior(block: str) -> bool:
            probe = _RollupMemoryPromptDraft(prior_block=block, memory_json=draft.memory_json)
            return self._fits_draft(probe)

        draft.prior_block = shrink_text_until(
            draft.prior_block,
            fits=fits_prior,
            empty_block=empty.prior_block,
        )

    def _greedy_pack_turns(self, draft: _RollupMemoryPromptDraft, aged_out_turns: list[str]) -> None:
        greedy_pack_turn_blocks(
            draft.turn_blocks,
            aged_out_turns,
            fits_with_blocks=lambda blocks: self._fits_draft(
                _RollupMemoryPromptDraft(
                    prior_block=draft.prior_block,
                    memory_json=draft.memory_json,
                    turn_blocks=blocks,
                ),
            ),
            remaining_turn_chars=lambda: self._budget.remaining_turn_char_budget(self._render_user_body(draft)),
            append_partial_when_packed=True,
        )


def fit_rollup_memory_prompt(
    *,
    system_prompt: str,
    response_format: type[BaseModel] | None,
    previous_playbook_json: str | None,
    aged_out_turns: list[str],
    active_user_memories: list[MemoryPromptItem],
    recompress: bool,
) -> RollupMemoryPromptFit | None:
    if not aged_out_turns:
        return None
    return RollupMemoryPromptFitter(
        system_prompt=system_prompt,
        response_format=response_format,
        recompress=recompress,
    ).fit(
        previous_playbook_json=previous_playbook_json,
        aged_out_turns=aged_out_turns,
        active_user_memories=active_user_memories,
    )
