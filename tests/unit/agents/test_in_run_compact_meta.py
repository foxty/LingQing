"""Unit tests for in-run compact_meta merge."""

from apps.tenant_app_service.agents.context.compact.in_run_compact_meta import build_compact_event, merge_compact_meta


def test_build_compact_event_computes_saved_tokens():
    event = build_compact_event(
        trigger_tokens=20_000,
        threshold_tokens=10_000,
        soft_token_budget=10_000,
        prefix_message_count=4,
        prefix_chars=8000,
        summary_chars=1200,
        tokens_after_estimated=12_000,
        cutoff_message_id="tool-abc",
        through_agent_run_message_id=42,
        summarizer_duration_ms=150.5,
    )
    assert event["tokens_saved_estimated"] == 8000
    assert event["through_agent_run_message_id"] == 42
    assert event["summarizer_duration_ms"] == 150.5


def test_merge_compact_meta_increments_and_caps_history():
    first = build_compact_event(
        trigger_tokens=1,
        threshold_tokens=1,
        soft_token_budget=None,
        prefix_message_count=1,
        prefix_chars=1,
        summary_chars=1,
        tokens_after_estimated=1,
        cutoff_message_id="a",
        through_agent_run_message_id=None,
        summarizer_duration_ms=1.0,
    )
    meta = merge_compact_meta(None, first)
    assert meta["compact_count"] == 1
    assert meta["last"] == first
    assert meta["history"] == [first]

    for index in range(12):
        event = dict(first)
        event["cutoff_message_id"] = f"id-{index}"
        meta = merge_compact_meta(meta, event)

    assert meta["compact_count"] == 13
    assert len(meta["history"]) == 10
    assert meta["history"][0]["cutoff_message_id"] == "id-2"
    assert meta["last"]["cutoff_message_id"] == "id-11"