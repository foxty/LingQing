"""Parse and resolve model context window from catalog metadata and profile params."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, TypeAlias, cast

from apps.shared.llm_providers.input_modalities import normalize_input_modalities
from apps.shared.llm_providers.runtime_types import ModelParams

DEFAULT_CONTEXT_WINDOW_TOKENS = 128_000

__all__ = [
    "DEFAULT_CONTEXT_WINDOW_TOKENS",
    "ContextLimits",
    "ModelProfileParams",
    "context_window_tokens",
    "normalize_model_params",
    "parse_context_window",
    "resolve_context_limits",
]

# ``llm_model_profiles.params`` or ``ResolvedModelConfig.params`` (temperature, max_tokens, context_window, …).
ModelProfileParams: TypeAlias = Mapping[str, Any]


def parse_context_window(value: object) -> int | None:
    """Parse ``context_window`` from catalog metadata or profile params."""
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value if value > 0 else None
    if isinstance(value, float) and value.is_integer():
        parsed = int(value)
        return parsed if parsed > 0 else None
    if isinstance(value, str):
        stripped = value.strip().replace("_", "").replace(",", "")
        if stripped.isdigit():
            parsed = int(stripped)
            return parsed if parsed > 0 else None
    return None


def context_window_tokens(profile_params: ModelProfileParams | None = None) -> int:
    """Total context window (input + output budget) for the bound model profile."""
    if profile_params is not None:
        limit = parse_context_window(profile_params.get("context_window"))
        if limit is not None:
            return limit
    return DEFAULT_CONTEXT_WINDOW_TOKENS


def normalize_model_params(raw: dict[str, Any] | None) -> ModelParams | None:
    """Normalize persisted profile params (e.g. coerce context_window to int)."""
    if raw is None:
        return None
    params: ModelParams = dict(raw)
    if "context_window" in params:
        limit = parse_context_window(params["context_window"])
        if limit is None:
            params.pop("context_window", None)
        else:
            params["context_window"] = limit
    if "input_modalities" in params:
        normalized = normalize_input_modalities(params["input_modalities"])
        if normalized is None:
            params.pop("input_modalities", None)
        else:
            params["input_modalities"] = normalized
    return cast(ModelParams, params)


@dataclass(frozen=True, slots=True)
class ContextLimits:
    """Profile context window used for in-run compact threshold (ratio × window)."""

    context_window: int


def resolve_context_limits(profile_params: ModelProfileParams | None = None) -> ContextLimits:
    return ContextLimits(context_window=context_window_tokens(profile_params))
