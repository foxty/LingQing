"""Build the rollup prompt and constrain changes to the memories shown to the extractor."""

import json
from dataclasses import dataclass

from pydantic import BaseModel

from apps.shared.common.token_estimate import CHARS_PER_TOKEN
from apps.shared.infra.llm.token_counter import estimate_prompt_tokens
from apps.shared.infra.logging import get_logger
from apps.tenant_app_service.agents.context.derive.extraction_dtos import (
    AddMemoryExtraction,
    MemoryChangeExtraction,
    MemoryPromptItem,
)
from apps.tenant_app_service.agents.context.derive.memory_budget import MEMORY_EXTRACTION_MAX_INPUT_TOKENS

logger = get_logger(__name__)


@dataclass(frozen=True)
class ExtractionPrompt:
    text: str
    included_memory_ids: frozenset[int]
    omitted: int

    def allows(self, change: MemoryChangeExtraction) -> bool:
        if isinstance(change, AddMemoryExtraction):
            # An omitted memory might contradict the proposed addition.
            return self.omitted == 0
        return change.target_id in self.included_memory_ids


def build_extraction_prompt(
    *,
    system_prompt: str,
    response_format: type[BaseModel] | None,
    previous_summary: str | None,
    previous_playbook: str | None,
    new_summary: str,
    aged_out_turns: list[str],
    active_user_memories: list[MemoryPromptItem],
) -> ExtractionPrompt | None:
    turns = "\n\n".join(f"Turn {index}:\n{block}" for index, block in enumerate(aged_out_turns, 1))
    prefix = f"""Extract structured memory from this thread rollup.

Previous thread summary:
{previous_summary or "(none)"}

Previous thread playbook (thread context only):
{previous_playbook or "(none)"}

New cumulative thread summary:
{new_summary}

Active user memories (reference data for user_memory_changes only):
"""
    suffix = f"\n\nTurns merged in this rollup:\n{turns}\n"
    fixed = estimate_prompt_tokens(system_prompt, prefix + suffix, response_format)
    # Reserve the largest possible JSON envelope. Never split an item or renumber turns.
    envelope = f'{{"omitted":{len(active_user_memories)},"items":[]}}'
    available = (MEMORY_EXTRACTION_MAX_INPUT_TOKENS - fixed) * CHARS_PER_TOKEN - len(envelope)
    if available < 0:
        logger.warning("Skipping memory extraction: rollup exceeds the input budget")
        return None
    entries = []
    included_memory_ids = set()
    for item in active_user_memories:
        entry = json.dumps(item, ensure_ascii=False, separators=(",", ":"))
        cost = len(entry) + (1 if entries else 0)  # separating comma
        if cost <= available:
            entries.append(entry)
            included_memory_ids.add(item["id"])
            available -= cost
    omitted = len(active_user_memories) - len(entries)
    packed = f'{{"omitted":{omitted},"items":[{",".join(entries)}]}}'
    if omitted:
        logger.info("Omitted %s of %s user memories from the extraction snapshot", omitted, len(active_user_memories))
    return ExtractionPrompt(
        text=prefix + packed + suffix, included_memory_ids=frozenset(included_memory_ids), omitted=omitted
    )
