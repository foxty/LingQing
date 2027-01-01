"""Create LangChain model instances from resolved tenant registry config."""

from __future__ import annotations

from typing import Any

from langchain_core.embeddings import Embeddings
from langchain_core.language_models import BaseChatModel

from apps.shared.common.exceptions import ValidationError
from apps.shared.infra.llm.thinking import (
    apply_thinking_to_chat_kwargs,
    build_thinking_request_payload,
    coerce_thinking_effort_value,
)
from apps.shared.infra.logging import get_logger
from apps.shared.llm_providers.domain import ModelProfileCategory, ResolvedModelConfig

logger = get_logger(__name__)


def create_chat_model(
    resolved: ResolvedModelConfig,
    *,
    thinking_effort: str | None = None,
) -> BaseChatModel:
    """Create a ChatOpenAI instance from a resolved registry profile."""
    if resolved.category not in (ModelProfileCategory.LLM, ModelProfileCategory.VISION):
        raise ValidationError(f"Cannot create a chat model for category '{resolved.category}'")

    is_llm = resolved.category == ModelProfileCategory.LLM
    params = (resolved.params or {}) if is_llm else {}
    temperature = params.get("temperature", 0.1) if is_llm else None
    max_tokens = params.get("max_tokens")
    top_p = params.get("top_p")
    effort = coerce_thinking_effort_value(thinking_effort, resolved)[0] if is_llm else ""

    logger.info(
        "Creating chat model profile=%s model_id=%s provider=%s thinking_effort=%s",
        resolved.profile_name,
        resolved.model_id,
        resolved.provider_display_name,
        effort,
    )
    return _create_openai_compatible_chat_model(
        resolved=resolved,
        model_id=resolved.model_id,
        api_base=resolved.api_base,
        api_key=resolved.api_key,
        temperature=temperature,
        top_p=top_p,
        max_tokens=max_tokens,
        thinking_effort=effort,
    )


def create_embeddings(resolved: ResolvedModelConfig) -> Embeddings:
    """Create OpenAIEmbeddings from a resolved embedding profile."""
    from langchain_openai import OpenAIEmbeddings

    logger.info(
        "Creating embedding model profile=%s model_id=%s provider=%s",
        resolved.profile_name,
        resolved.model_id,
        resolved.provider_display_name,
    )
    return OpenAIEmbeddings(
        model=resolved.model_id,
        api_key=resolved.api_key,
        base_url=resolved.api_base,
        check_embedding_ctx_length=False,
    )


def _create_openai_compatible_chat_model(
    *,
    resolved: ResolvedModelConfig,
    model_id: str,
    api_base: str,
    api_key: str,
    temperature: float | None,
    top_p: float | None,
    max_tokens: int | None,
    thinking_effort: str,
) -> BaseChatModel:
    from langchain_openai import ChatOpenAI
    from openai import Timeout

    kwargs: dict[str, Any] = {
        "model": model_id,
        "api_key": api_key,
        "base_url": api_base,
        "stream_usage": False,
    }
    if resolved.category == ModelProfileCategory.LLM:
        # Fail fast on unreachable hosts, but allow long pauses while the model reasons.
        kwargs["timeout"] = Timeout(180.0, connect=5.0)
        kwargs["max_retries"] = 1
    if temperature is not None:
        kwargs["temperature"] = temperature
    apply_thinking_to_chat_kwargs(kwargs, resolved=resolved, thinking_effort=thinking_effort)
    wire = build_thinking_request_payload(thinking_effort, resolved)
    logger.info(
        "Thinking wire format model_id=%s effort=%s chat_reasoning_effort=%s observability=%s",
        resolved.model_id,
        thinking_effort,
        kwargs.get("reasoning_effort", "(field omitted)"),
        wire,
    )
    if top_p is not None:
        kwargs["top_p"] = top_p
    if max_tokens is not None:
        kwargs["max_tokens"] = max_tokens
    return ChatOpenAI(**kwargs)
