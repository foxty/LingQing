"""Rollup memory extraction prompt fitting."""

from apps.shared.common.token_estimate import CHARS_PER_TOKEN
from apps.tenant_app_service.agents.context.derive.extraction_dtos import MemoryExtractionResult
from apps.tenant_app_service.agents.context.derive.memory_budget import MEMORY_EXTRACTION_MAX_INPUT_TOKENS
from apps.tenant_app_service.agents.context.derive.rollup_memory_prompt import (
    RollupMemoryPromptFitter,
    fit_rollup_memory_prompt,
)


def test_greedy_pack_stops_before_exceeding_single_budget():
    system = "sys " * 50
    huge_prior = "prior " * 20_000
    turns = [f"Turn body {index} " + "x" * 4_000 for index in range(12)]
    fit = fit_rollup_memory_prompt(
        system_prompt=system,
        response_format=MemoryExtractionResult,
        previous_playbook_json='{"narrative":"' + huge_prior + '","goals":["g"]}',
        aged_out_turns=turns,
        active_user_memories=[],
        recompress=False,
    )
    assert fit is not None
    assert 0 < fit.turns_included < len(turns)


def test_oversized_first_turn_is_truncated_not_dropped():
    system = "instructions"
    turns = ["User: " + "z" * (MEMORY_EXTRACTION_MAX_INPUT_TOKENS * 20)]
    fit = fit_rollup_memory_prompt(
        system_prompt=system,
        response_format=MemoryExtractionResult,
        previous_playbook_json=None,
        aged_out_turns=turns,
        active_user_memories=[],
        recompress=False,
    )
    assert fit is not None
    assert fit.turns_included == 1
    assert "truncated for extraction budget" in fit.text


def test_huge_rollup_still_produces_prompt():
    system = "sys " * 40
    huge = "x" * 30_000
    turns = [f"Turn {i} " + "y" * 3_000 for i in range(12)]
    memories = [{"id": index, "kind": "fact", "content": f"m{index}", "protected": False} for index in range(1, 6)]
    prompt = RollupMemoryPromptFitter(
        system_prompt=system,
        response_format=MemoryExtractionResult,
        recompress=False,
    ).fit(
        previous_playbook_json='{"narrative":"' + huge + '","goals":["g"]}',
        aged_out_turns=turns,
        active_user_memories=memories,
    )
    assert prompt.text
    assert 0 < len(prompt.text) < MEMORY_EXTRACTION_MAX_INPUT_TOKENS * CHARS_PER_TOKEN * 2
    assert "Turn 1:" in prompt.text