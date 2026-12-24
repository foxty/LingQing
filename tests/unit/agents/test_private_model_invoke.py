import pytest
from langchain_core.callbacks.base import AsyncCallbackHandler
from langchain_core.language_models.fake_chat_models import FakeListChatModel
from langchain_core.messages import HumanMessage
from langchain_core.runnables import RunnableLambda

from apps.tenant_app_service.agents.metrics import agent_metrics_instrumentation
from apps.tenant_app_service.agents.metrics.agent_metrics_v3_storage import get_storage
from apps.tenant_app_service.agents.private_model_invoke import invoke_private_model

_METRICS = {"metrics_model_key": "test-model", "configured_model_id": "test-model"}


@pytest.fixture
def metrics_storage(monkeypatch):
    memory_storage = get_storage("memory")
    memory_storage._events.clear()
    monkeypatch.setattr(agent_metrics_instrumentation, "get_metrics_storage", lambda: memory_storage)
    return memory_storage


@pytest.mark.asyncio
async def test_private_provider_preserves_token_events_without_tracing_bytes(runnable_config, metrics_storage):
    private = "data:image/png;base64,ZGVtbw=="
    received = []

    class Model(FakeListChatModel):
        async def _astream(self, messages, *args, **kwargs):
            received.append(messages)
            async for chunk in super()._astream(messages, *args, **kwargs):
                yield chunk

    model = Model(responses=["answer"])

    async def call(_: None, config):
        merged = {**config, "configurable": {**(config.get("configurable") or {}), **runnable_config["configurable"]}}
        return await invoke_private_model(
            model,
            [HumanMessage(content=[{"type": "image_url", "image_url": {"url": private}}])],
            trace_prompt=[HumanMessage(content="visible")],
            config=merged,
            **_METRICS,
        )

    events = [event async for event in RunnableLambda(call).astream_events(None, version="v2")]
    assert private in repr(received)
    assert private not in repr(events)
    assert (
        "".join(event["data"]["chunk"].content for event in events if event["event"] == "on_chat_model_stream")
        == "answer"
    )


@pytest.mark.asyncio
async def test_private_provider_redacts_errors_before_callbacks(runnable_config, metrics_storage):
    private = "private_image_data"
    errors = []

    class Trace(AsyncCallbackHandler):
        async def on_llm_error(self, error, **kwargs):
            errors.append(str(error))

    async def fail(messages):
        raise ValueError(f"{private} {messages!r}")

    with pytest.raises(RuntimeError, match="The provider could not process the attached images") as exc:
        await invoke_private_model(
            RunnableLambda(fail),
            [HumanMessage(content=private)],
            trace_prompt=[],
            config={**runnable_config, "callbacks": [Trace()]},
            **_METRICS,
        )
    assert private not in str(exc.value)
    assert errors == ["The provider could not process the attached images."]