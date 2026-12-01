"""Unit tests for in-run summary splicing. No database and no LLM."""

from unittest.mock import AsyncMock, MagicMock

import pytest
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage

from apps.shared.llm_providers.context_limits import ContextLimits, MODEL_OUTPUT_HEADROOM_TOKENS
from apps.tenant_app_service.agents.memory.agent_run_summary_service import (
    compact_prepared_messages,
    older_tool_round_prefix,
    splice_run_summary,
)
from apps.tenant_app_service.agents.memory.transcript_split import (
    effective_in_run_compact_threshold,
    split_pinned_and_run_transcript,
)
from apps.tenant_app_service.agents.ports.agent_run_context_port import RunSummaryRecord


def test_split_long_term_and_run_uses_trigger_not_last_human():
    messages = [
        SystemMessage(content="thread summary", additional_kwargs={"summary_type": "thread_summary"}),
        HumanMessage(id="h-old", content="old ask"),
        AIMessage(id="ai-old", content="old answer"),
        HumanMessage(id="trigger", content="current ask"),
        AIMessage(id="ai-run", content="working"),
    ]
    pinned, run_transcript = split_pinned_and_run_transcript(messages, trigger_message_id="trigger")
    assert pinned[-1].id == "trigger"
    assert pinned[1].id == "h-old"
    assert [m.id for m in run_transcript] == ["ai-run"]


def test_split_long_term_falls_back_when_trigger_missing():
    messages = [
        HumanMessage(id="h1", content="only human"),
        AIMessage(id="ai-1", content="answer"),
    ]
    pinned, run_transcript = split_pinned_and_run_transcript(messages, trigger_message_id="missing")
    assert pinned == messages[:1]
    assert run_transcript == messages[1:]


def test_splice_respects_explicit_trigger_when_later_human_exists():
    """Regression: last-human split would treat a follow-up human in run as boundary."""
    history = [
        HumanMessage(id="trigger", content="scorecard"),
        AIMessage(id="ai-1", content="ok"),
        HumanMessage(id="h-in-run", content="clarify"),
    ]
    run_ai = AIMessage(
        id="ai-2",
        content="tool",
        tool_calls=[{"id": "c1", "name": "sql", "args": {}}],
    )
    messages = history + [run_ai]

    spliced = splice_run_summary(
        messages,
        summary_text="compressed",
        cutoff_message_id=None,
        trigger_message_id="trigger",
    )
    assert spliced[0].id == "trigger"
    assert spliced[1].additional_kwargs.get("summary_type") == "agent_run_summary"
    assert spliced[2].id == "ai-1"
    assert spliced[3].id == "h-in-run"


def test_effective_compact_threshold_uses_soft_cap():
    limits = ContextLimits(context_window=128_000, in_run_compact_threshold=128_000 - MODEL_OUTPUT_HEADROOM_TOKENS)
    assert effective_in_run_compact_threshold(limits, soft_token_budget=24_000) == 24_000
    assert effective_in_run_compact_threshold(limits, soft_token_budget=None) == limits.in_run_compact_threshold


def _mock_context_port(*, existing: RunSummaryRecord | None = None) -> AsyncMock:
    port = AsyncMock()
    port.get_in_run_summary.return_value = existing
    return port


def test_older_tool_round_prefix_keeps_the_latest_round():
    first_ai = AIMessage(id="ai-1", content="search", tool_calls=[{"id": "c1", "name": "search", "args": {}}])
    first_tool = ToolMessage(id="tool-1", content="big", tool_call_id="c1")
    second_ai = AIMessage(id="ai-2", content="fetch", tool_calls=[{"id": "c2", "name": "fetch", "args": {}}])
    second_tool = ToolMessage(id="tool-2", content="fresh", tool_call_id="c2")

    prefix, tail = older_tool_round_prefix([first_ai, first_tool, second_ai, second_tool])

    assert [message.id for message in prefix] == ["ai-1", "tool-1"]
    assert [message.id for message in tail] == ["ai-2", "tool-2"]


def test_single_tool_round_is_not_a_prefix():
    ai = AIMessage(id="ai-1", content="search", tool_calls=[{"id": "c1", "name": "search", "args": {}}])
    tool = ToolMessage(id="tool-1", content="big", tool_call_id="c1")

    prefix, tail = older_tool_round_prefix([ai, tool])

    assert prefix == []
    assert [message.id for message in tail] == ["ai-1", "tool-1"]


def test_splice_drops_prefix_and_keeps_trigger_human():
    history = [
        SystemMessage(content="thread", additional_kwargs={"summary_type": "thread_summary"}),
        HumanMessage(id="old", content="old ask"),
        AIMessage(id="old-ai", content="old answer"),
        HumanMessage(id="trigger", content="current ask"),
    ]
    prefix_ai = AIMessage(id="ai-1", content="search", tool_calls=[{"id": "c1", "name": "search", "args": {}}])
    prefix_tool = ToolMessage(id="tool-1", content="big", tool_call_id="c1")
    tail_ai = AIMessage(id="ai-2", content="fetch", tool_calls=[{"id": "c2", "name": "fetch", "args": {}}])

    spliced = splice_run_summary(
        history + [prefix_ai, prefix_tool, tail_ai],
        summary_text="did the search",
        cutoff_message_id="tool-1",
    )

    assert spliced[3].content == "current ask"
    assert spliced[4].additional_kwargs["summary_type"] == "agent_run_summary"
    assert "did the search" in spliced[4].content
    assert [message.id for message in spliced[5:]] == ["ai-2"]


@pytest.mark.asyncio
async def test_existing_run_summary_is_spliced_when_under_budget(monkeypatch):
    port = _mock_context_port(
        existing=RunSummaryRecord(summary_text="did the search", cutoff_message_id="tool-1"),
    )
    monkeypatch.setattr(
        "apps.tenant_app_service.agents.memory.agent_run_summary_service.count_tokens",
        lambda *args, **kwargs: 1,
    )

    human = HumanMessage(id="trigger", content="current ask")
    prefix_ai = AIMessage(id="ai-1", content="search", tool_calls=[{"id": "c1", "name": "search", "args": {}}])
    prefix_tool = ToolMessage(id="tool-1", content="big", tool_call_id="c1")
    tail_ai = AIMessage(id="ai-2", content="fetch", tool_calls=[{"id": "c2", "name": "fetch", "args": {}}])

    result = await compact_prepared_messages(
        [human, prefix_ai, prefix_tool, tail_ai],
        db=AsyncMock(),
        tenant_id=1,
        thread_id="thread-1",
        run_id="run-1",
        tools=[],
        agent_run_port=port,
    )

    port.upsert_in_run_summary.assert_not_called()
    assert result[1].additional_kwargs["summary_type"] == "agent_run_summary"
    assert [message.id for message in result if getattr(message, "id", None)] == ["trigger", "ai-2"]


@pytest.mark.asyncio
async def test_compact_without_context_port_returns_messages_unchanged():
    messages = [
        HumanMessage(id="trigger", content="ask"),
        AIMessage(id="ai-1", content="answer"),
    ]
    result = await compact_prepared_messages(
        list(messages),
        db=AsyncMock(),
        tenant_id=1,
        thread_id="thread-1",
        run_id="run-1",
        tools=[],
        agent_run_port=None,
    )
    assert result == messages


@pytest.mark.asyncio
async def test_over_budget_latest_tool_round_is_left_verbatim(monkeypatch):
    port = _mock_context_port(existing=None)
    monkeypatch.setattr(
        "apps.tenant_app_service.agents.memory.agent_run_summary_service.count_tokens",
        lambda *args, **kwargs: 10**9,
    )

    human = HumanMessage(id="trigger", content="current ask")
    ai = AIMessage(id="ai-1", content="search", tool_calls=[{"id": "c1", "name": "search", "args": {}}])
    tool = ToolMessage(id="tool-1", content="fresh", tool_call_id="c1")

    result = await compact_prepared_messages(
        [human, ai, tool],
        db=AsyncMock(),
        tenant_id=1,
        thread_id="thread-1",
        run_id="run-1",
        tools=[],
        agent_run_port=port,
    )

    port.upsert_in_run_summary.assert_not_called()
    assert [message.id for message in result] == ["trigger", "ai-1", "tool-1"]


@pytest.mark.asyncio
async def test_compact_uses_context_limits_threshold(monkeypatch):
    """Profile-scoped limits gate compact; default 128K would not trigger here."""
    port = _mock_context_port(existing=None)
    port.generate_in_run_summary = AsyncMock(return_value="compressed")
    call_count = 0

    def _fake_count(*args, **kwargs):
        nonlocal call_count
        call_count += 1
        return 500 if call_count == 1 else 1

    monkeypatch.setattr(
        "apps.tenant_app_service.agents.memory.agent_run_summary_service.count_tokens",
        _fake_count,
    )

    human = HumanMessage(id="trigger", content="current ask")
    prefix_ai = AIMessage(id="ai-1", content="search", tool_calls=[{"id": "c1", "name": "search", "args": {}}])
    prefix_tool = ToolMessage(id="tool-1", content="big", tool_call_id="c1")
    tail_ai = AIMessage(id="ai-2", content="fetch", tool_calls=[{"id": "c2", "name": "fetch", "args": {}}])

    limits = ContextLimits(context_window=512, in_run_compact_threshold=512 - MODEL_OUTPUT_HEADROOM_TOKENS)
    await compact_prepared_messages(
        [human, prefix_ai, prefix_tool, tail_ai],
        db=AsyncMock(),
        tenant_id=1,
        thread_id="thread-1",
        run_id="run-1",
        tools=[],
        agent_run_port=port,
        context_limits=limits,
    )

    port.generate_in_run_summary.assert_awaited_once()
