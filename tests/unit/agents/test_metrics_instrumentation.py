"""Tests for V3 metrics instrumentation on AgentBase."""

import pytest


@pytest.mark.asyncio
async def test_media_metrics_are_scoped_to_the_provider_call(runtime_context, monkeypatch):
    import asyncio
    from unittest.mock import AsyncMock

    from langchain_core.messages import AIMessage

    from apps.tenant_app_service.agents.metrics import agent_metrics_instrumentation as metrics

    storage = AsyncMock()
    monkeypatch.setattr(metrics, "get_metrics_storage", lambda: storage)

    async def invoke(operation, profile_id):
        attribution = metrics.ModelAttribution(operation, profile_id, f"test-{profile_id}")
        if operation == "parse_image_describe":
            async with metrics.llm_call_tracker(
                attribution.model_id, runtime_context, model_attribution=attribution
            ) as tracker:
                tracker.record_response(AIMessage(content="test"))
            return
        metrics.record_tool_model_call(attribution, duration_ms=12.5)

    async def execute(name, operation, profile_id):
        async with metrics.tool_call_tracker(
            name, str(profile_id), {"file_ref": f"threads/{profile_id}"}, runtime_context
        ) as tracker:
            await asyncio.create_task(invoke(operation, profile_id))
            tracker.record_result("private output")

    await asyncio.gather(execute("parse_audio", "parse_audio", 1), execute("parse_image", "parse_image_describe", 2))
    async with metrics.llm_call_tracker("test-chat", runtime_context) as tracker:
        tracker.record_response(AIMessage(content="test"))
    events = [call.args[0] for call in storage.save_event.await_args_list]
    assert len(events) == 4
    assert "operation" not in events[-1].extra_context
    for event in events[:-1]:
        assert "private output" not in repr(event.extra_context)
        tags = event.extra_context.get("media_model", event.extra_context)
        expected = 1 if event.context.tool_name == "parse_audio" else 2
        assert tags["profile_id"] == expected
        assert tags["model_id"] == f"test-{expected}"
        assert tags["operation"] == ("parse_audio" if expected == 1 else "parse_image_describe")


@pytest.mark.asyncio
async def test_tool_metrics_store_sizes_without_payload_previews(runtime_context, monkeypatch):
    from unittest.mock import AsyncMock

    from apps.tenant_app_service.agents.metrics import agent_metrics_instrumentation as metrics

    storage = AsyncMock()
    monkeypatch.setattr(metrics, "get_metrics_storage", lambda: storage)

    tool_args = {"query": "test query", "file_ref": "threads/sample.png"}
    result = {"data": "private transcript"}
    async with metrics.tool_call_tracker("custom_extract", "call-file", tool_args, runtime_context) as tracker:
        tracker.record_result(result)

    event = storage.save_event.await_args.args[0]
    assert event.input_size == len(metrics._serialize_to_string(tool_args))
    assert event.output_size == len(metrics._serialize_to_string(result))
    assert event.extra_context == {}
    assert "test query" not in repr(event)
    assert "private transcript" not in repr(event)


@pytest.mark.asyncio
async def test_llm_tracker_persists_prompt_context_stats(runtime_context, monkeypatch):
    """LLM tracker should persist prompt-context stats into event context."""
    from langchain_core.messages import AIMessage

    from apps.tenant_app_service.agents.domain import PromptContextStats
    from apps.tenant_app_service.agents.metrics import agent_metrics_instrumentation
    from apps.tenant_app_service.agents.metrics.agent_metrics_instrumentation import llm_call_tracker
    from apps.tenant_app_service.agents.metrics.agent_metrics_v3_storage import get_storage

    memory_storage = get_storage("memory")
    memory_storage._events.clear()
    monkeypatch.setattr(agent_metrics_instrumentation, "get_metrics_storage", lambda: memory_storage)

    prompt_context_stats = PromptContextStats(
        original_count=12,
        sanitized_count=1,
        trimmed_count=3,
        compressed_transient=2,
        compressed_chars_saved=88,
        final_count=9,
    )

    async with llm_call_tracker(
        "test_model",
        runtime_context,
        prompt_context_stats=prompt_context_stats,
    ) as tracker:
        tracker.record_response(
            AIMessage(
                content="ok",
                usage_metadata={
                    "input_tokens": 10,
                    "output_tokens": 5,
                    "total_tokens": 15,
                },
            )
        )

    events = memory_storage._events.get(runtime_context.session_id, [])
    assert len(events) == 1
    event = events[0]

    assert event.context.message_count == 9
    assert "message_prep" in event.extra_context
    assert event.extra_context["message_prep"]["final_count"] == 9
    assert event.extra_context["message_prep"]["compressed_chars_saved"] == 88


@pytest.mark.asyncio
async def test_llm_tracker_persists_usage_details_from_usage_metadata(runtime_context, monkeypatch):
    from langchain_core.messages import AIMessage

    from apps.tenant_app_service.agents.metrics import agent_metrics_instrumentation
    from apps.tenant_app_service.agents.metrics.agent_metrics_instrumentation import llm_call_tracker
    from apps.tenant_app_service.agents.metrics.agent_metrics_v3_storage import get_storage

    memory_storage = get_storage("memory")
    memory_storage._events.clear()
    monkeypatch.setattr(agent_metrics_instrumentation, "get_metrics_storage", lambda: memory_storage)

    async with llm_call_tracker("test_model", runtime_context) as tracker:
        tracker.record_response(
            AIMessage(
                content="ok",
                usage_metadata={
                    "input_tokens": 200,
                    "output_tokens": 30,
                    "total_tokens": 230,
                    "input_token_details": {"cache_read": 150},
                    "output_token_details": {"reasoning_tokens": 11},
                },
            )
        )

    event = memory_storage._events[runtime_context.session_id][0]
    assert event.extra_context["usage_details"]["cache_read_input_tokens"] == 150
    assert event.extra_context["usage_details"]["reasoning_tokens"] == 11


@pytest.mark.asyncio
async def test_tool_sizes_use_serialized_payload_length(runtime_context, monkeypatch):
    """Tool metrics keep serialized sizes and omit payload copies."""
    from apps.tenant_app_service.agents.metrics import agent_metrics_instrumentation
    from apps.tenant_app_service.agents.metrics.agent_metrics_instrumentation import tool_call_tracker
    from apps.tenant_app_service.agents.metrics.agent_metrics_v3_storage import get_storage

    memory_storage = get_storage("memory")
    monkeypatch.setattr(agent_metrics_instrumentation, "get_metrics_storage", lambda: memory_storage)

    tool_args = {
        "query": "test query",
        "filters": {"status": "active", "priority": [1, 2, 3]},
        "limit": 10,
        "nested": {"data": {"value": 123}},
    }
    result = {"success": True, "data": [{"id": 1, "name": "test"}]}

    async with tool_call_tracker("test_tool", "call_123", tool_args, runtime_context) as tracker:
        tracker.record_result(result)

    event = memory_storage._events.get(runtime_context.session_id, [])[0]
    assert event.input_size == len(agent_metrics_instrumentation._serialize_to_string(tool_args))
    assert event.output_size == len(agent_metrics_instrumentation._serialize_to_string(result))
    assert "tool_input_preview" not in event.extra_context
    assert "tool_output_preview" not in event.extra_context
    assert "test query" not in repr(event.extra_context)


@pytest.mark.asyncio
async def test_tool_tracker_record_error_persists_error_status(runtime_context, monkeypatch):
    """Explicit record_error should persist TOOL_CALL with error status."""
    from apps.shared.observability.domain import CallStatus
    from apps.tenant_app_service.agents.metrics import agent_metrics_instrumentation
    from apps.tenant_app_service.agents.metrics.agent_metrics_v3_storage import get_storage

    memory_storage = get_storage("memory")
    monkeypatch.setattr(agent_metrics_instrumentation, "get_metrics_storage", lambda: memory_storage)

    from apps.tenant_app_service.agents.metrics.agent_metrics_instrumentation import tool_call_tracker

    async with tool_call_tracker("test_tool", "call_456", {"query": "demo"}, runtime_context) as tracker:
        tracker.record_error(RuntimeError("Business failure"))

    events = memory_storage._events.get(runtime_context.session_id, [])
    assert len(events) == 1
    event = events[0]
    assert event.status == CallStatus.ERROR
    assert event.error_message == "Business failure"
