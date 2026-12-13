"""Unit tests for thread playbook prompt rendering."""

from apps.shared.common.domain.memory import MemoryKind
from apps.shared.infra.llm.token_counter import count_tokens
from apps.tenant_app_service.chat.domain.thread.playbook import (
    PlaybookEntry,
    ThreadOperationalPlaybook,
)
from apps.tenant_app_service.chat.domain.thread.playbook_prompt import format_thread_playbook_for_prompt


def test_format_thread_playbook_includes_goals_and_avoid():
    playbook = ThreadOperationalPlaybook(
        goals=["Ship memory framework"],
        anti_patterns=[
            PlaybookEntry(
                kind=MemoryKind.ANTI_PATTERN,
                content="Do not skip tenant filter",
                confidence=0.9,
            )
        ],
    )
    text = format_thread_playbook_for_prompt(playbook, max_tokens=500)
    assert "Ship memory framework" in text
    assert "Do not skip tenant filter" in text


def test_format_thread_playbook_skips_large_entries_without_clipping_smaller_ones():
    goal = "Check sample figures\nUse the second fixture"
    expected = f"# Thread playbook\n\n## Goals\n- {goal}"
    playbook = ThreadOperationalPlaybook(goals=[f"Large first goal\n{'Detail ' * 100}", goal])

    text = format_thread_playbook_for_prompt(playbook, max_tokens=count_tokens([], system_prompt=expected))

    assert text == expected


def test_format_thread_playbook_returns_no_block_if_nothing_fits():
    playbook = ThreadOperationalPlaybook(goals=["Check sample figures"])
    assert format_thread_playbook_for_prompt(playbook, max_tokens=5) == ""
