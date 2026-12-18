"""Core executor for stateless LLM calls.

Uses LangChain directly for model-agnostic execution without state management.
Metrics collection via agent_metrics_instrumentation for consistency.

Retries: only the **transport** lane lives here (see ``retry_predicates.is_transient_llm_error``).
Prompt-shrinking retries belong in ``MiniAgentService`` capabilities, not in this module.
"""

from dataclasses import replace

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage
from sqlalchemy.ext.asyncio import AsyncSession

from apps.shared.common.async_retry import retry_async_with_attempts
from apps.shared.infra.llm.llm_model_resolver import create_chat_model
from apps.shared.infra.llm.token_counter import estimate_prompt_tokens
from apps.shared.infra.logging import get_logger
from apps.shared.llm_providers.context_window import context_window_tokens
from apps.shared.llm_providers.service import LLMProviderConfigService
from apps.tenant_app_service.agents.domain import AgentRuntimeContext
from apps.tenant_app_service.agents.message_content import extract_output_token_count, normalize_message_content
from apps.tenant_app_service.agents.metrics.agent_metrics_instrumentation import llm_call_tracker
from apps.tenant_app_service.agents.mini.domain import MiniAgentConfig, MiniAgentResult
from apps.tenant_app_service.agents.mini.retry_predicates import is_transient_llm_error

logger = get_logger(__name__)


class MiniAgentExecutor:
    """Core executor for stateless LLM calls."""

    def __init__(self, db: AsyncSession):
        self.db = db
        self.logger = logger

    async def execute(self, config: MiniAgentConfig, context: AgentRuntimeContext, user_prompt: str) -> MiniAgentResult:
        if not context.tenant:
            raise ValueError("Tenant context not available for mini agent execution")

        service = LLMProviderConfigService(context.tenant.tenant_id, self.db)
        resolved = await service.resolve_default_llm_profile(mini=True)
        input_tokens = estimate_prompt_tokens(config.system_prompt, user_prompt, config.response_format)
        profile_params = dict(resolved.params or {})
        profile_max = profile_params.get("max_tokens")
        output_tokens = config.max_tokens if config.max_tokens is not None else profile_max
        if output_tokens is None:
            output_tokens = 4096
        if config.max_tokens is not None:
            profile_params["max_tokens"] = config.max_tokens
            resolved = replace(resolved, params=profile_params)
        if input_tokens + output_tokens > context_window_tokens(resolved.params):
            raise ValueError(f"{config.agent_name} prompt and output reserve exceed the model context window")

        model_key = resolved.profile_name
        configured_model_id = resolved.model_id
        model = create_chat_model(resolved)

        messages = [
            SystemMessage(content=config.system_prompt),
            HumanMessage(content=user_prompt),
        ]

        max_retries = 3
        base_delay = 1.0

        if config.response_format:
            model = model.with_structured_output(config.response_format)

        async def invoke(_attempt: int) -> MiniAgentResult:
            async with llm_call_tracker(
                model_key,
                context,
                configured_model_id=configured_model_id,
            ) as tracker:
                response = await model.ainvoke(messages, config={"tags": ["mini-agent"]})
                tracker.record_response(response)
                logger.debug("MiniAgent %s completed", config.agent_name)

                if config.response_format:
                    return MiniAgentResult(structured_data=response.model_dump())
                raw = response.content if hasattr(response, "content") else str(response)
                text = normalize_message_content(raw)
                if isinstance(response, AIMessage) and not text.strip():
                    finish = (getattr(response, "response_metadata", None) or {}).get("finish_reason")
                    self.logger.warning(
                        "MiniAgent %s returned no visible text (output_tokens=%s finish_reason=%s)",
                        config.agent_name,
                        extract_output_token_count(response),
                        finish,
                    )
                return MiniAgentResult(content=text or None)

        def _log_transient_retry(exc: BaseException, attempt: int) -> None:
            delay = base_delay * (2**attempt)
            logger.warning(
                "MiniAgent LLM call failed (attempt %s/%s), retrying in %ss: %s",
                attempt + 1,
                max_retries,
                delay,
                type(exc).__name__,
            )

        result = await retry_async_with_attempts(
            invoke,
            max_attempts=max_retries,
            is_retryable=lambda exc, _attempt: is_transient_llm_error(exc),
            before_retry=_log_transient_retry,
            delay_before_retry=lambda attempt: base_delay * (2**attempt),
            exhausted_log=f"MiniAgent {config.agent_name} failed after {max_retries} attempts",
        )
        assert result is not None
        return result
