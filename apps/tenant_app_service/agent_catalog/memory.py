"""Typed agent ``memory`` config (domain); mirrors ``agents.yaml`` and API DTO shape."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from apps.shared.common.domain.base_domain_model import BaseDomainModel

CONFIG_KEY_MEMORY = "memory"
CONFIG_KEY_MAX_LOOP_ITERATIONS = "max_loop_iterations"
CONFIG_KEY_MODEL_PROFILE_ID = "model_profile_id"


@dataclass
class InRunSummaryMemory(BaseDomainModel):
    input_budget_ratio: float | None = None
    soft_token_budget: int | None = None

    def to_raw(self) -> dict[str, Any]:
        payload: dict[str, Any] = {}
        if self.input_budget_ratio is not None:
            payload["input_budget_ratio"] = self.input_budget_ratio
        if self.soft_token_budget is not None:
            payload["soft_token_budget"] = self.soft_token_budget
        return payload

    @classmethod
    def from_raw(cls, raw: object) -> InRunSummaryMemory | None:
        if not isinstance(raw, dict):
            return None
        ratio: float | None = None
        if raw.get("input_budget_ratio") is not None:
            try:
                parsed = float(raw["input_budget_ratio"])
                if parsed > 0:
                    ratio = parsed
            except (TypeError, ValueError):
                pass
        soft: int | None = None
        if raw.get("soft_token_budget") is not None:
            try:
                parsed = int(raw["soft_token_budget"])
                if parsed > 0:
                    soft = parsed
            except (TypeError, ValueError):
                pass
        if ratio is None and soft is None:
            return None
        return cls(input_budget_ratio=ratio, soft_token_budget=soft)


@dataclass
class AgentMemoryRuntime(BaseDomainModel):
    in_run_summary: InRunSummaryMemory | None = None

    def to_raw(self) -> dict[str, Any]:
        payload: dict[str, Any] = {}
        if self.in_run_summary is not None:
            nested = self.in_run_summary.to_raw()
            if nested:
                payload["in_run_summary"] = nested
        return payload

    @classmethod
    def from_raw(cls, raw: object) -> AgentMemoryRuntime | None:
        if not isinstance(raw, dict):
            return None
        in_run = InRunSummaryMemory.from_raw(raw.get("in_run_summary"))
        if in_run is None:
            return None
        return cls(in_run_summary=in_run)


@dataclass
class AgentMemory(BaseDomainModel):
    runtime: AgentMemoryRuntime | None = None

    def to_raw(self) -> dict[str, Any]:
        payload: dict[str, Any] = {}
        if self.runtime is not None:
            nested = self.runtime.to_raw()
            if nested:
                payload["runtime"] = nested
        return payload

    @classmethod
    def from_storage(cls, raw: dict[str, Any]) -> AgentMemory | None:
        block = raw.get(CONFIG_KEY_MEMORY)
        if isinstance(block, dict) and block:
            runtime = AgentMemoryRuntime.from_raw(block.get("runtime"))
            if runtime is not None:
                return cls(runtime=runtime)
            return cls() if block else None
        in_run = InRunSummaryMemory.from_raw(
            {
                "input_budget_ratio": raw.get("in_run_summary_input_budget_ratio"),
                "soft_token_budget": raw.get("in_run_summary_soft_token_budget"),
            }
        )
        if in_run is None:
            return None
        return cls(runtime=AgentMemoryRuntime(in_run_summary=in_run))
