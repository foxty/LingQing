"""Unit tests for thread rollup advisory lock keys."""

from apps.tenant_app_service.chat.thread_rollup_lock import (
    thread_rollup_advisory_lock_keys,
)
from apps.tenant_app_service.chat.application.turn.admission import thread_advisory_lock_keys


def test_rollup_advisory_keys_stable_and_distinct_from_turn_admission():
    rollup = thread_rollup_advisory_lock_keys(1, "thread-abc")
    assert rollup == thread_rollup_advisory_lock_keys(1, "thread-abc")
    turn = thread_advisory_lock_keys(1, "thread-abc")
    assert rollup != turn