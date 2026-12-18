"""Unit tests for playbook compaction caps."""

from apps.tenant_app_service.chat.domain.thread.playbook import PlaybookEntry, ThreadOperationalPlaybook
from apps.tenant_app_service.chat.domain.thread.playbook import NARRATIVE_MAX_CHARS
from apps.shared.common.domain.memory import MemoryKind


def test_compact_truncates_narrative_and_caps_lists():
    playbook = ThreadOperationalPlaybook(
        narrative="n" * (NARRATIVE_MAX_CHARS + 50),
        goals=[f"goal-{index}" for index in range(12)],
        constraints=[
            PlaybookEntry(kind=MemoryKind.GUARDRAIL, content="c" * 500, confidence=0.9) for _ in range(10)
        ],
    )
    compact = playbook.compact()
    assert len(compact.narrative) <= NARRATIVE_MAX_CHARS
    assert len(compact.goals) == 5
    assert len(compact.constraints) == 6
    assert all(len(item.content) <= 200 for item in compact.constraints)