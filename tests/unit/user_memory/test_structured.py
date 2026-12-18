"""Typed user memory structured metadata."""

from datetime import UTC, datetime

from apps.tenant_app_service.user_memory.structured import MemoryReinforcement, UserMemoryStructured


def test_reinforcement_round_trips_storage():
    stamp = datetime(2026, 1, 1, tzinfo=UTC)
    block = MemoryReinforcement(
        confirmation_count=3,
        last_confirmed_at=stamp,
        thread_ids=("thread-a", "thread-b"),
    )
    payload = UserMemoryStructured(reinforcement=block)
    restored = UserMemoryStructured.from_storage(payload.to_storage())
    assert restored.confirmation_count == 3
    assert restored.reinforcement is not None
    assert restored.reinforcement.last_confirmed_at == stamp
    assert restored.reinforcement.thread_ids == ("thread-a", "thread-b")


def test_from_storage_tolerates_partial_or_invalid():
    assert UserMemoryStructured.from_storage(None).confirmation_count == 0
    assert UserMemoryStructured.from_storage({"reinforcement": "bad"}).confirmation_count == 0
    assert (
        UserMemoryStructured.from_storage({"reinforcement": {"confirmation_count": 2}}).confirmation_count == 2
    )