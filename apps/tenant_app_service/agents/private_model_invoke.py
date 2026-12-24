"""Invoke with private provider inputs while keeping normal graph token events."""

import asyncio
from contextvars import Context
from typing import Any

from langchain_core.callbacks.base import AsyncCallbackHandler
from langchain_core.callbacks.manager import AsyncCallbackManager, AsyncCallbackManagerForLLMRun
from langchain_core.messages import AIMessage, BaseMessage
from langchain_core.outputs import ChatGeneration, ChatGenerationChunk, LLMResult
from langchain_core.runnables import Runnable, RunnableConfig
from langchain_core.tracers._streaming import _StreamingCallbackHandler
from langsmith import tracing_context

from apps.shared.infra.logging import get_logger
from apps.tenant_app_service.agents.context import extract_runtime_context
from apps.tenant_app_service.agents.metrics import llm_call_tracker

logger = get_logger(__name__)


class _TokenRelay(AsyncCallbackHandler):
    """Only output tokens can cross from the private provider run to graph callbacks."""

    run_inline = True

    def __init__(self, target: AsyncCallbackManagerForLLMRun):
        self._target = target

    async def on_llm_new_token(self, token: str, *, chunk: ChatGenerationChunk | None = None, **kwargs) -> None:
        await self._target.on_llm_new_token(token, chunk=chunk)


async def _execute_private_model(
    model: Runnable,
    provider_prompt: list[BaseMessage],
    *,
    trace_prompt: list[BaseMessage],
    config: RunnableConfig,
) -> AIMessage:
    """Provider invoke with redacted trace surface (no metrics)."""
    manager = AsyncCallbackManager.configure(
        inheritable_callbacks=config.get("callbacks"),
        inheritable_tags=config.get("tags"),
        inheritable_metadata=config.get("metadata"),
    )
    (run,) = await manager.on_chat_model_start(
        {"name": "Private multimodal model"},
        [trace_prompt],
        name="Private multimodal model",
    )
    stream = any(isinstance(handler, _StreamingCallbackHandler) for handler in manager.handlers)

    async def invoke() -> AIMessage:
        # A detached task also prevents RunnableConfig/contextvar inheritance.
        with tracing_context(enabled=False):
            return await model.ainvoke(
                provider_prompt,
                config={"callbacks": [_TokenRelay(run)] if stream else []},
                stream=stream,
            )

    try:
        response = await asyncio.create_task(invoke(), context=Context())
    except asyncio.CancelledError as exc:
        await run.on_llm_error(exc)
        raise
    except Exception as exc:
        # Some providers embed request values in error responses; log the real failure for operators.
        logger.warning(
            "private_multimodal_invoke_failed error_type=%s error=%s",
            type(exc).__name__,
            exc,
            exc_info=True,
        )
        error = RuntimeError("The provider could not process the attached images.")
        await run.on_llm_error(error)
        raise error from None
    await run.on_llm_end(LLMResult(generations=[[ChatGeneration(message=response)]]))
    return response


async def invoke_private_model(
    model: Runnable,
    provider_prompt: list[BaseMessage],
    *,
    trace_prompt: list[BaseMessage],
    config: RunnableConfig,
    metrics_model_key: str,
    configured_model_id: str,
    max_output_tokens: int | None = None,
    thinking_context: dict[str, Any] | None = None,
) -> AIMessage:
    """No provider inputs, errors or inherited callbacks enter the graph's trace."""
    runtime = extract_runtime_context(config)
    async with llm_call_tracker(
        metrics_model_key,
        runtime,
        configured_model_id=configured_model_id,
        max_output_tokens=max_output_tokens,
        thinking_context=thinking_context,
    ) as tracker:
        response = await _execute_private_model(
            model,
            provider_prompt,
            trace_prompt=trace_prompt,
            config=config,
        )
        tracker.record_response(response)
        return response
