"""Shared prompt fit helpers."""

from apps.tenant_app_service.agents.context.derive.prompt_fit import (
    greedy_pack_turn_blocks,
    shrink_text_until,
)


def test_greedy_pack_stops_when_packed_and_partial_disabled():
    packed: list[str] = ["small"]
    greedy_pack_turn_blocks(
        packed,
        ["huge" * 1000, "never"],
        fits_with_blocks=lambda blocks: len(blocks) <= 1,
        remaining_turn_chars=lambda: 0,
        append_partial_when_packed=False,
    )
    assert packed == ["small"]


def test_shrink_text_until_empty_fallback():
    result = shrink_text_until(
        "abcdefghijklmnop",
        fits=lambda s: len(s) <= 8,
        empty_block="(none)",
        min_chars=4,
    )
    assert len(result) <= 8