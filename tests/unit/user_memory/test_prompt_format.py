"""Unit tests for memory prompt formatting and retrieval service."""

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest

from apps.tenant_app_service.agents.token_counter import count_tokens
from apps.tenant_app_service.user_memory.domain import MemoryKind
from apps.tenant_app_service.user_memory.prompt_format import format_user_learned_memory_for_prompt
from apps.tenant_app_service.user_memory.services import UserMemoryService


def test_format_user_learned_memory_groups_by_kind():
    text = format_user_learned_memory_for_prompt(
        [(MemoryKind.PREFERENCE, "Use USD"), (MemoryKind.GUARDRAIL, "No prod DELETE")],
    )
    assert text.index("## Guardrails\n- No prod DELETE") < text.index("## Preferences\n- Use USD")


def _row(id_: int, kind: MemoryKind, content: str) -> SimpleNamespace:
    return SimpleNamespace(id=id_, kind=kind.value, content=content)


@pytest.mark.asyncio
async def test_user_memory_service_keeps_safeguards_ahead_of_preferences_even_past_the_item_cap():
    service = UserMemoryService(MagicMock(), tenant_id=1)
    service._repo = MagicMock(
        list_active_for_user=AsyncMock(
            return_value=[
                _row(1, MemoryKind.PREFERENCE, "Use metric units"),
                _row(2, MemoryKind.GUARDRAIL, "Confirm units before converting"),
                _row(3, MemoryKind.ANTI_PATTERN, "Avoid rounding intermediate values"),
                *[_row(i, MemoryKind.GUARDRAIL, f"Check sample rule {i}") for i in range(4, 23)],
            ]
        )
    )

    text = await service.render_prompt_markdown(99)

    assert "Confirm units before converting" in text
    assert "Avoid rounding intermediate values" in text
    assert "Use metric units" not in text
    assert text.count("\n- ") == 21


@pytest.mark.asyncio
async def test_user_memory_service_selects_by_kind_priority_then_id():
    service = UserMemoryService(MagicMock(), tenant_id=1)
    service._repo = MagicMock(
        list_active_for_user=AsyncMock(
            return_value=[
                _row(4, MemoryKind.FACT, "Default timezone is UTC"),
                _row(2, MemoryKind.PREFERENCE, "Use dark backgrounds"),
                _row(1, MemoryKind.PREFERENCE, "Use metric units"),
                _row(3, MemoryKind.PLAYBOOK, "Start with the schema catalog"),
            ]
        )
    )

    text = await service.render_prompt_markdown(99)

    # Preferences outrank playbooks and facts; newer id wins within the same kind.
    assert text.index("Use dark backgrounds") < text.index("Use metric units")
    assert text.index("Use metric units") < text.index("Start with the schema catalog")
    assert text.index("Start with the schema catalog") < text.index("Default timezone is UTC")


@pytest.mark.asyncio
async def test_user_memory_budget_skips_oversized_memory_and_keeps_complete_smaller_rows():
    guardrail = "Use sample data\nOnly use real data after approval"
    fact = "Default timezone is UTC"
    expected = format_user_learned_memory_for_prompt([(MemoryKind.GUARDRAIL, guardrail), (MemoryKind.FACT, fact)])
    budget = count_tokens([], system_prompt=expected)
    service = UserMemoryService(MagicMock(), tenant_id=1)
    service._repo = MagicMock(
        list_active_for_user=AsyncMock(
            return_value=[
                _row(2, MemoryKind.GUARDRAIL, f"Long guardrail\n{'Extra detail ' * 50}"),
                _row(3, MemoryKind.GUARDRAIL, guardrail),
                _row(4, MemoryKind.FACT, fact),
            ]
        )
    )

    text = await service.render_prompt_markdown(99, budget_tokens=budget)

    assert text == expected
    assert guardrail in text
    assert "Long guardrail" not in text


@pytest.mark.asyncio
@pytest.mark.parametrize("budget", [0, 25])
async def test_user_memory_budget_returns_no_block_if_no_whole_row_fits(budget):
    service = UserMemoryService(MagicMock(), tenant_id=1)
    service._repo = MagicMock(
        list_active_for_user=AsyncMock(
            return_value=[_row(1, MemoryKind.GUARDRAIL, "Confirm units before converting")],
        )
    )

    assert await service.render_prompt_markdown(99, budget_tokens=budget) == ""
    assert "Confirm units before converting" in await service.render_prompt_markdown(99)
