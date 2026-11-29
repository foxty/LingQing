"""AgentBase - Base class for all agents.

This module provides a reusable foundation for building agents with common
functionality like message trimming, stats tracking, and tool execution.

Architecture:
- AgentBase handles all generic logic (trimming, stats, limits, cleanup)
- Subclasses only need to define tools and system prompt
- Configuration-driven behavior for easy customization
"""

import time
from abc import ABC
from collections.abc import Awaitable, Callable
from dataclasses import asdict
from datetime import UTC, datetime
from typing import Any, List, Literal, TypeVar
from uuid import uuid4

from langchain_core.messages import (
    AIMessage,
    BaseMessage,
    SystemMessage,
    ToolMessage,
)
from langchain_core.runnables import RunnableConfig
from langgraph.graph import END, START, StateGraph
from typing_extensions import NotRequired, TypedDict

from apps.shared.infra.logging import get_logger
from apps.tenant_app_service.agents.agent_config import AgentConfig
from apps.tenant_app_service.agents.context import extract_runtime_context
from apps.tenant_app_service.agents.domain import (
    AgentLoadedConfig,
    AgentRuntimeContext,
    PromptContextStats,
    SkillState,
    ToolCache,
    ToolCallCounts,
)
from apps.tenant_app_service.agents.hitl_message import is_hitl_approval_request
from apps.tenant_app_service.agents.memory.agent_run_summary_service import compact_prepared_messages
from apps.tenant_app_service.agents.message_content import ensure_visible_ai_content
from apps.tenant_app_service.agents.message_preparer import MessagePreparer
from apps.tenant_app_service.agents.metrics import llm_call_tracker
from apps.tenant_app_service.agents.model_binding_manager import ModelBindingManager
from apps.tenant_app_service.agents.ports.agent_run_port import AgentRunPort
from apps.tenant_app_service.agents.ports.resolve_agent_run_port import resolve_agent_run_port
from apps.tenant_app_service.agents.ports.run_scope import AgentRunScope
from apps.tenant_app_service.agents.runtime_environment import build_runtime_environment_message
from apps.tenant_app_service.agents.tool_executor import ToolExecutor

_GraphDbT = TypeVar("_GraphDbT")


class AgentState(TypedDict):
    """Base state schema for all agents."""

    messages: List[BaseMessage]  # Full message list (manually managed, no reducer)
    loop_count: int
    tool_call_counts: ToolCallCounts
    tool_cache: NotRequired[ToolCache]
    skill_state: NotRequired[SkillState]  # Skill runtime state
    tool_limit_blocked: NotRequired[bool]  # True after a tool hit its limit; one text-only LLM turn then stop
    run_cancelled: NotRequired[bool]  # User/agent run stop; route to save_messages


class AgentBase(ABC):
    def __init__(
        self,
        config: AgentLoadedConfig,
        *,
        config_overrides: dict | None = None,
    ):
        """Create an agent from a resolved document. Does not load YAML or catalog.

        Args:
            config: YAML-shaped agent document (``agent_id`` is a field)
            config_overrides: Optional overlay, e.g. ``{'max_loop_iterations': 10}``
        """
        self.agent_config = AgentConfig(config, config_overrides=config_overrides)
        self.logger = get_logger(__name__, self.agent_config.agent_name)
        self._model_binding_manager = ModelBindingManager(self.agent_config, self.logger)

        # Components for message and tool handling
        self.message_preparer = MessagePreparer(self.agent_config.agent_name)
        self.tool_executor = ToolExecutor(
            self.agent_config,
            self.agent_config.agent_name,
        )

        self.logger.info(f"Agent initialized: {self.agent_config}")

    @property
    def agent_id(self) -> int:
        """Get agent ID."""
        return self.agent_config.agent_id

    @property
    def agent_name(self) -> str:
        """Get agent name."""
        return self.agent_config.agent_name

    def _default_skill_state(self) -> SkillState:
        """Return default skill state for a run."""
        return {
            "loaded_skills": [],
            "skill_switch_loop": -1,
            "skill_history": [],
        }

    def _get_skill_state(self, state: AgentState, runtime: AgentRuntimeContext) -> SkillState:
        """Get normalized skill state from AgentState.

        This is the single source of truth for per-run skill state.
        """
        raw_state: SkillState = state.get("skill_state") or self._default_skill_state()
        loaded_skills_raw = raw_state.get("loaded_skills", [])

        try:
            loaded_skills = self.agent_config.normalize_loaded_skills(loaded_skills_raw, runtime)
        except ValueError as e:
            self.logger.warning("Invalid loaded_skills in state, resetting to base mode: %s", e)
            loaded_skills = []

        return {
            "loaded_skills": loaded_skills,
            "skill_switch_loop": raw_state.get("skill_switch_loop", -1),
            "skill_history": raw_state.get("skill_history", []),
        }

    @staticmethod
    def _run_id_from_config(config: RunnableConfig) -> str:
        run_id = config.get("configurable", {}).get("run_id")
        if not run_id:
            from apps.shared.common.exceptions import ValidationError

            raise ValidationError("configurable.run_id is required for conversation persistence")
        return str(run_id)

    @staticmethod
    def _require_agent_run_port(config: RunnableConfig) -> AgentRunPort:
        return resolve_agent_run_port(config)

    @staticmethod
    def _run_scope(config: RunnableConfig, runtime: AgentRuntimeContext, agent_id: int) -> AgentRunScope:
        run_id = config.get("configurable", {}).get("run_id")
        if not run_id:
            from apps.shared.common.exceptions import ValidationError

            raise ValidationError("configurable.run_id is required for run scope")
        return AgentRunScope(
            tenant_id=runtime.user.tenant_id,
            thread_id=runtime.thread_id,
            run_id=str(run_id),
            agent_id=agent_id,
        )

    async def _cooperative_run_cancelled(self, state: AgentState, config: RunnableConfig) -> bool:
        if state.get("run_cancelled"):
            return True
        run_id = config.get("configurable", {}).get("run_id")
        if not run_id:
            return False
        port = resolve_agent_run_port(config)
        return await port.is_run_cancelled(str(run_id))

    def _build_cancelled_llm_update(
        self,
        state: AgentState,
        *,
        skill_state: SkillState,
        loop_count: int,
        current_messages: list[BaseMessage],
    ) -> dict:
        response = AIMessage(
            id=str(uuid4()),
            content="Generation was stopped.",
            additional_kwargs={"timestamp": datetime.now(UTC).isoformat(), "run_cancelled": True},
        )
        return {
            "messages": [*current_messages, response],
            "loop_count": loop_count + 1,
            "skill_state": skill_state,
            "run_cancelled": True,
        }

    async def _load_history(self, state: AgentState, config: RunnableConfig | None = None) -> dict:
        """Load conversation history from database (first node in graph).

        Context loading:
        1. Parent context (if sub-agent)
        2. Latest thread summary, recent main pairs, and this run's messages
        3. Current turn messages

        Args:
            state: Current agent state with new user message
            config: Runtime configuration with thread_id and db_session

        Returns:
            State update with merged messages
        """
        from langchain_core.messages import SystemMessage

        assert config is not None
        if config.get("configurable", {}).get("skip_load_history"):
            self.logger.info("Skipping load_history (checkpoint resume)")
            return {}

        if await self._cooperative_run_cancelled(state, config):
            self.logger.info("Agent run cancelled before load_history for agent %s", self.agent_config.agent_name)
            return {"run_cancelled": True}

        runtime = extract_runtime_context(config)
        configurable = config.get("configurable") or {}
        context_messages: list = []

        # ============================================
        # Layer 1: Parent Context (if sub-agent)
        # ============================================
        parent_context = configurable.get("parent_context")
        if parent_context and parent_context.get("summary"):
            context_messages.append(
                SystemMessage(
                    content=f"# Parent Conversation Context\n\n{parent_context['summary']}",
                    additional_kwargs={
                        "context_type": "parent_context",
                        "parent_thread_id": parent_context.get("thread_id"),
                    },
                )
            )
            self.logger.debug(f"Loaded parent context for agent {self.agent_config.agent_name}")

        run_id = configurable.get("run_id")
        run_port = self._require_agent_run_port(config)
        scope = self._run_scope(config, runtime, self.agent_config.agent_id)
        historical_messages = await run_port.load_prompt_context(scope)

        historical_messages = await run_port.hydrate_prompt_messages(
            historical_messages,
            tenant_id=runtime.tenant.tenant_id,
        )

        context_messages.extend(historical_messages)

        # ============================================
        # Layer 5: Current Messages
        # ============================================
        current_messages = state.get("messages", [])
        combined = context_messages + current_messages

        self.logger.info(
            "context_load_turn_merge thread_id=%s run_id=%s session_id=%s agent=%s "
            "parent_context=%s historical=%s current_turn=%s combined=%s",
            runtime.thread_id,
            str(run_id) if run_id else None,
            runtime.session_id,
            self.agent_config.agent_name,
            bool(parent_context and parent_context.get("summary")),
            len(historical_messages),
            len(current_messages),
            len(combined),
        )

        return {"messages": combined}

    def _prepare_system_messages(
        self,
        runtime: AgentRuntimeContext,
        loop_count: int,
        loaded_skills: list[str],
    ) -> List[SystemMessage]:
        """Prepare system messages for LLM call.

        Args:
            runtime: Runtime context with tenant, user, agent info
            loop_count: Current iteration count

        Returns:
            List of system messages (ephemeral, not saved to state)
        """
        # 1. Dynamic: system prompt scoped to tenant/user
        full_prompt = self.agent_config.get_system_prompt(loaded_skills, runtime)
        system_messages: list[SystemMessage] = []
        if full_prompt:
            system_messages.append(SystemMessage(content=full_prompt))

        system_messages.append(
            SystemMessage(content=build_runtime_environment_message(runtime))
        )

        return system_messages

    def _is_finalize_text_only(self, state: AgentState, loop_count: int | None = None) -> bool:
        """True when the next LLM turn must not bind tools (tool limit or max loop)."""
        current = loop_count if loop_count is not None else state.get("loop_count", 0)
        return bool(
            state.get("tool_limit_blocked", False)
            or current >= self.agent_config.max_loop_iterations
        )

    def _finalize_system_message(self, state: AgentState, loop_count: int) -> SystemMessage | None:
        if not self._is_finalize_text_only(state, loop_count):
            return None
        if state.get("tool_limit_blocked"):
            content = (
                "⚠️ A tool has reached its maximum call limit for this turn. "
                "Do not call any tools. Respond to the user with a final summary "
                "using only information already in the conversation."
            )
        else:
            content = (
                "⚠️ Maximum agent iterations reached for this turn. "
                "Do not call any tools. Respond to the user with a final summary "
                "using only information already in the conversation."
            )
            self.logger.warning(
                "Agent %s max loop finalize LLM at loop_count=%s (max=%s)",
                self.agent_config.agent_name,
                loop_count,
                self.agent_config.max_loop_iterations,
            )
        return SystemMessage(content=content)

    async def _with_graph_db_session(
        self,
        config: RunnableConfig,
        coro_factory: Callable[[Any], Awaitable[_GraphDbT]],
    ) -> _GraphDbT:
        db_session = config.get("configurable", {}).get("db_session")
        if db_session is not None:
            return await coro_factory(db_session)
        from apps.shared.infra.db.session import app_db_session

        async with app_db_session() as db:
            return await coro_factory(db)

    async def _invoke_llm_turn(
        self,
        state: AgentState,
        config: RunnableConfig,
        runtime: AgentRuntimeContext,
        loop_count: int,
        loaded_skills: list[str],
        current_messages: list[BaseMessage],
    ) -> tuple[AIMessage, set[str], PromptContextStats, int]:
        """Prepare prompt, bind model, invoke LLM, and return response plus prep metadata."""
        system_messages = self._prepare_system_messages(runtime, loop_count, loaded_skills)
        finalize_message = self._finalize_system_message(state, loop_count)
        if finalize_message is not None:
            system_messages.append(finalize_message)

        messages, removed_message_ids, prompt_context_stats = await self.message_preparer.prepare_for_llm(
            current_messages, system_messages, config
        )
        self.logger.info("Prompt context stats: %s", asdict(prompt_context_stats))

        finalize_text_only = self._is_finalize_text_only(state, loop_count)
        tools = [] if finalize_text_only else self.agent_config.get_tools(loaded_skills, runtime)

        run_id = (config.get("configurable") or {}).get("run_id")
        thinking_effort = config.get("configurable", {}).get("thinking_effort", "none")
        model_profile_id = self.agent_config.model_profile_id()

        if run_id and runtime.thread_id:
            messages = await self._with_graph_db_session(
                config,
                lambda db: compact_prepared_messages(
                    messages,
                    db=db,
                    tenant_id=runtime.tenant.tenant_id,
                    thread_id=runtime.thread_id,
                    run_id=str(run_id),
                    tools=tools,
                    agent_run_port=resolve_agent_run_port(config),
                    model_profile_id=model_profile_id,
                ),
            )
        model_with_tools = await self._with_graph_db_session(
            config,
            lambda db: self._model_binding_manager.get_or_create(
                model_profile_id=model_profile_id,
                loaded_skills=loaded_skills,
                tools=tools,
                tenant_id=runtime.tenant.tenant_id,
                db=db,
                thinking_effort=thinking_effort,
            ),
        )

        configured_model_id = self._model_binding_manager.get_configured_model_id()
        profile_label = self._model_binding_manager.get_profile_label()
        metrics_model = configured_model_id or profile_label or "unknown"
        max_output_tokens = self._model_binding_manager.get_max_output_tokens()
        async with llm_call_tracker(
            metrics_model,
            runtime,
            prompt_context_stats=prompt_context_stats,
            configured_model_id=configured_model_id,
            max_output_tokens=max_output_tokens,
            thinking_context=self._model_binding_manager.get_thinking_metrics_context(),
        ) as tracker:
            response = await model_with_tools.ainvoke(messages, config=config, stream=False)
            if response:
                response = ensure_visible_ai_content(response)
            tracker.record_response(response)

        return response, removed_message_ids, prompt_context_stats, len(messages)

    @staticmethod
    def _build_llm_error_message(exc: Exception) -> AIMessage:
        return AIMessage(
            id=str(uuid4()),
            content=f"⚠️ LLM call failed: {exc}",
            additional_kwargs={
                "timestamp": datetime.now(UTC).isoformat(),
                "error": True,
            },
        )

    def _normalize_finalize_llm_response(
        self,
        response: AIMessage,
        state: AgentState,
        loop_count: int,
    ) -> AIMessage:
        response.additional_kwargs.setdefault("timestamp", datetime.now(UTC).isoformat())
        if not self._is_finalize_text_only(state, loop_count) or not getattr(response, "tool_calls", None):
            return response
        fallback = (
            "I reached the tool call limit for this turn; here is what I can answer from earlier results."
            if state.get("tool_limit_blocked")
            else "I reached the maximum iterations for this turn; here is what I can answer from earlier results."
        )
        return AIMessage(
            id=response.id,
            content=response.content or fallback,
            tool_calls=[],
            additional_kwargs=dict(response.additional_kwargs),
        )

    @staticmethod
    def _build_llm_call_state_update(
        *,
        current_messages: list[BaseMessage],
        removed_message_ids: set[str],
        response: AIMessage,
        loop_count: int,
        skill_state: SkillState,
    ) -> dict:
        new_messages = [msg for msg in current_messages if msg.id not in removed_message_ids]
        new_messages.append(response)
        return {
            "messages": new_messages,
            "loop_count": loop_count + 1,
            "skill_state": skill_state,
        }

    async def _llm_call(self, state: AgentState, config: RunnableConfig | None = None) -> dict:
        """Call the LLM with automatic stats tracking and message management."""
        assert config is not None
        loop_count = state.get("loop_count", 0)
        tool_call_counts = state.get("tool_call_counts", {})
        runtime = extract_runtime_context(config)
        skill_state = self._get_skill_state(state, runtime)
        loaded_skills = skill_state.get("loaded_skills", [])
        current_messages = state["messages"]

        if await self._cooperative_run_cancelled(state, config):
            self.logger.info("Agent run cancelled before LLM call for agent %s", self.agent_config.agent_name)
            return self._build_cancelled_llm_update(
                state,
                skill_state=skill_state,
                loop_count=loop_count,
                current_messages=current_messages,
            )

        start_time = time.time()
        removed_message_ids: set[str] = set()
        prompt_message_count = 0
        try:
            response, removed_message_ids, _, prompt_message_count = await self._invoke_llm_turn(
                state,
                config,
                runtime,
                loop_count,
                loaded_skills,
                current_messages,
            )
        except Exception as exc:
            self.logger.error("LLM call failed for agent %s: %s", self.agent_config.agent_name, exc, exc_info=True)
            response = self._build_llm_error_message(exc)

        duration_ms = (time.time() - start_time) * 1000
        skill_info = f"(loaded_skills={loaded_skills})"
        self.logger.info(
            "LLM call completed for agent %s %s with %s messages "
            "(iteration %s, tool usage: %s, duration: %.2fms)",
            self.agent_config.agent_name,
            skill_info,
            prompt_message_count,
            loop_count,
            tool_call_counts,
            duration_ms,
        )

        if response:
            response = self._normalize_finalize_llm_response(response, state, loop_count)
        return self._build_llm_call_state_update(
            current_messages=current_messages,
            removed_message_ids=removed_message_ids,
            response=response,
            loop_count=loop_count,
            skill_state=skill_state,
        )

    async def _tool_node(self, state: AgentState, config: RunnableConfig | None = None) -> dict:
        assert config is not None
        if await self._cooperative_run_cancelled(state, config):
            self.logger.info("Agent run cancelled before tool execution for agent %s", self.agent_config.agent_name)
            return {"run_cancelled": True}

        last = state["messages"][-1]
        tool_calls = getattr(last, "tool_calls", None)
        results = []
        runtime = extract_runtime_context(config)
        tenant_info = f"{runtime.user.tenant_name} (ID: {runtime.user.tenant_id})"
        tool_call_counts = state.get("tool_call_counts", {}).copy()
        tool_cache = state.get("tool_cache", {}).copy()
        tool_limit_blocked = False
        skill_state = self._get_skill_state(state, runtime)
        loaded_skills = skill_state.get("loaded_skills", [])

        if tool_calls:
            skill_info = f"(loaded_skills={loaded_skills})"
            self.logger.info(f"Executing {len(tool_calls)} tool calls for tenant {tenant_info} {skill_info}")

            for idx, call in enumerate(tool_calls):
                tool_name = call["name"]

                # Handle skill control tools in framework state before next llm_call.
                if self.agent_config.has_skills(runtime) and tool_name in {
                    "load_skill",
                    "unload_skill",
                }:
                    tool_call_id = call["id"]
                    tool_args = call.get("args", {})
                    reason = tool_args.get("reason", "")

                    additional_kwargs = {
                        "timestamp": datetime.now(UTC).isoformat(),
                    }

                    available_skills = self.agent_config.get_resolved_skills(runtime)

                    if tool_name == "load_skill":
                        skill_name = tool_args.get("skill_name")
                        skill = available_skills.get(skill_name)
                        if skill_name in available_skills:
                            if skill_name not in loaded_skills:
                                loaded_skills.append(skill_name)
                            content = (
                                f"Loaded skill '{skill_name}' (scope: {skill.scope}). "
                                f"Skill scripts are at {skill.locator.container_skill_dir}/. "
                                f"Its prompt and tools will be merged into the next LLM iteration."
                            )
                        else:
                            error_msg = f"Invalid skill: {skill_name}. Available skills: {list(available_skills)}"
                            self.logger.warning(error_msg)
                            results.append(
                                ToolMessage(
                                    id=str(uuid4()),
                                    content=error_msg,
                                    tool_call_id=tool_call_id,
                                    additional_kwargs=additional_kwargs,
                                )
                            )
                            continue
                    elif tool_name == "unload_skill":
                        skill_name = tool_args.get("skill_name")
                        if skill_name in loaded_skills:
                            loaded_skills = [skill for skill in loaded_skills if skill != skill_name]
                            content = f"Unloaded skill: {skill_name}"
                        else:
                            content = f"Skill '{skill_name}' is not loaded."

                    self.logger.info(
                        "Skill state update requested via %s: loaded_skills=%s (reason=%s)",
                        tool_name,
                        loaded_skills,
                        reason,
                    )
                    results.append(
                        ToolMessage(
                            id=str(uuid4()),
                            content=content,
                            tool_call_id=tool_call_id,
                            additional_kwargs=additional_kwargs,
                        )
                    )

                    skill_state["loaded_skills"] = loaded_skills
                    skill_state["skill_switch_loop"] = state.get("loop_count", 0)
                    skill_history = skill_state.get("skill_history", [])
                    skill_history.append(
                        {
                            "action": tool_name,
                            "loaded_skills": loaded_skills,
                            "loop": state.get("loop_count", 0),
                            "reason": reason,
                        }
                    )
                    skill_state["skill_history"] = skill_history

                    # Keep executing remaining tool calls in this batch with the updated skill state.
                    continue

                # Regular tool execution
                tool_message, tool_call_counts, tool_cache = await self.tool_executor.execute_single_tool(
                    call,
                    tool_call_counts,
                    config,
                    loaded_skills=loaded_skills,
                    tool_cache=tool_cache,
                )
                results.append(tool_message)

                if self._handle_hitl_pause(tool_message=tool_message, tool_calls=tool_calls, idx=idx, results=results):
                    pause_state: AgentState = {
                        **state,
                        "messages": state.get("messages", []) + results,
                        "tool_call_counts": tool_call_counts,
                        "tool_cache": tool_cache,
                        "skill_state": skill_state,
                    }
                    await self._persist_run_messages(pause_state, config, mark_awaiting_hitl=True)
                    from langgraph.types import interrupt

                    proposal_id = (tool_message.additional_kwargs or {}).get("hitl", {}).get("proposal_id")
                    self.logger.info("HITL checkpoint interrupt for proposal_id=%s", proposal_id)
                    interrupt(
                        {
                            "interaction_type": "tool_approval",
                            "proposal_id": proposal_id,
                        }
                    )
                    break
                if self._handle_tool_limit_pause(
                    tool_message=tool_message, tool_calls=tool_calls, idx=idx, results=results
                ):
                    tool_limit_blocked = True
                    self.logger.info("Tool call limit reached, running final text-only LLM turn")
                    break

        merged_messages = state.get("messages", []) + results
        state_update = {
            "messages": merged_messages,
            "tool_call_counts": tool_call_counts,
            "tool_cache": tool_cache,
            "skill_state": skill_state,
            "tool_limit_blocked": tool_limit_blocked,
        }
        return state_update

    def _handle_hitl_pause(
        self,
        *,
        tool_message: ToolMessage,
        tool_calls: list[dict],
        idx: int,
        results: list[ToolMessage],
    ) -> bool:
        """Handle HITL approval-request pause behavior for remaining tool calls.

        Run lifecycle (``awaiting_hitl``) is set in ``_persist_run_messages`` immediately
        before ``interrupt()`` — not via graph routing to ``save_messages``.

        Returns:
            True if HITL pending is detected and remaining tool calls are skipped.
        """
        if not is_hitl_approval_request(tool_message):
            return False

        hitl_payload = tool_message.additional_kwargs.get("hitl", {})
        self.logger.info(
            "HITL approval requested for proposal_id=%s, pausing remaining tool calls",
            hitl_payload.get("proposal_id"),
        )

        from apps.tenant_app_service.agents.tools.tool_result import (
            ToolSkipCode,
            build_persisted_tool_skip_kwargs,
        )

        additional_kwargs = build_persisted_tool_skip_kwargs(
            ToolSkipCode.HITL_DEFERRED,
            timestamp=datetime.now(UTC).isoformat(),
        )
        for remaining_call in tool_calls[idx + 1 :]:
            results.append(
                ToolMessage(
                    id=str(uuid4()),
                    content="Skipped: Waiting for HITL approval",
                    tool_call_id=remaining_call["id"],
                    additional_kwargs=additional_kwargs,
                )
            )

        return True

    async def _persist_run_messages(
        self,
        state: AgentState,
        config: RunnableConfig,
        *,
        mark_awaiting_hitl: bool = False,
    ) -> None:
        """Persist run-scoped messages (shared by save_messages and HITL interrupt)."""
        runtime = extract_runtime_context(config)
        run_id = self._run_id_from_config(config)
        run_port = self._require_agent_run_port(config)
        messages_to_save = state.get("messages", [])
        if messages_to_save:
            await run_port.persist_run_messages(
                self._run_scope(config, runtime, self.agent_config.agent_id),
                messages_to_save,
                config,
                deduplicate=True,
            )
        if mark_awaiting_hitl:
            await self._pause_agent_run_for_hitl(config, run_id)

    def _handle_tool_limit_pause(
        self,
        *,
        tool_message: ToolMessage,
        tool_calls: list[dict],
        idx: int,
        results: list[ToolMessage],
    ) -> bool:
        """Stop the agent loop when a tool hits its configured call limit."""
        from apps.tenant_app_service.agents.tools.tool_result import (
            ToolSkipCode,
            build_persisted_tool_skip_kwargs,
            tool_kwargs_indicate_limit_exceeded,
        )

        if not tool_kwargs_indicate_limit_exceeded(tool_message.additional_kwargs):
            return False

        tool_name = (tool_message.additional_kwargs or {}).get("tool_name", "tool")
        self.logger.warning(
            "Tool '%s' exceeded call limit; scheduling final text-only LLM summary",
            tool_name,
        )
        additional_kwargs = build_persisted_tool_skip_kwargs(
            ToolSkipCode.TOOL_LIMIT_SIBLING,
            timestamp=datetime.now(UTC).isoformat(),
        )
        for remaining_call in tool_calls[idx + 1 :]:
            results.append(
                ToolMessage(
                    id=str(uuid4()),
                    content="Skipped: tool call limit reached for this turn",
                    tool_call_id=remaining_call["id"],
                    additional_kwargs=additional_kwargs,
                )
            )
        return True

    async def _save_messages(self, state: AgentState, config: RunnableConfig | None = None) -> dict:
        """Save all unsaved messages to database (executed after loop completes).

        Run transcript persistence is delegated to ``AgentRunContextPort`` from config.

        Note: state["messages"] only contains conversation messages (not ephemeral system prompts).
        Ephemeral system prompts are created in _prepare_messages and never added to state.

        Args:
            state: Current agent state
            config: Runtime configuration

        Returns:
            Empty dict (no state update needed)
        """
        assert config is not None
        await self._persist_run_messages(state, config)

        return {}

    async def _pause_agent_run_for_hitl(self, config: RunnableConfig, run_id: str) -> None:
        """Mark the agent run paused for HITL after run messages are persisted."""
        port = resolve_agent_run_port(config)
        await port.mark_run_awaiting_hitl(run_id)

    def _should_continue(self, state: AgentState) -> Literal["tool_node", "save_messages"]:
        """Determine if the agent should continue to tool execution or end.

        Stop conditions:
        1. No tool calls in last message (LLM decided to stop)
        2. Exceeded maximum iterations (force stop)

        Args:
            state: Current agent state

        Returns:
            Next node to execute: "tool_node" or "save_messages"
        """
        if state.get("run_cancelled"):
            self.logger.info("Agent %s ending after user/run cancel", self.agent_config.agent_name)
            return "save_messages"

        if state.get("tool_limit_blocked"):
            self.logger.info(
                "Agent %s ending after tool-limit finalize LLM turn",
                self.agent_config.agent_name,
            )
            return "save_messages"

        last_message = state["messages"][-1]
        loop_count = state.get("loop_count", 0)
        tool_call_counts = state.get("tool_call_counts", {})
        has_tool_calls = getattr(last_message, "tool_calls", None)
        max_loop = self.agent_config.max_loop_iterations

        if loop_count > max_loop:
            self.logger.warning(
                "Agent %s stopped (exceeded max iterations) after %s iterations (max=%s)",
                self.agent_config.agent_name,
                loop_count,
                max_loop,
            )
            return "save_messages"

        if not has_tool_calls:
            self.logger.info(
                "Agent %s stopped naturally after %s iterations",
                self.agent_config.agent_name,
                loop_count,
            )
            return "save_messages"

        self.logger.debug(
            "Continuing to tool execution (iteration %s), tool usage: %s",
            loop_count + 1,
            tool_call_counts,
        )
        return "tool_node"

    def build_graph(self) -> StateGraph:
        """Build the agent graph with integrated message management.

        Graph structure:
        START → load_history → llm_call ⇄ tool_node → save_messages → END

        Summarization is handled within llm_call node before LLM invocation.

        Subclasses can override this to customize the graph structure.

        Returns:
            StateGraph instance (not compiled)
        """
        graph = StateGraph(AgentState)

        # Add nodes
        graph.add_node("load_history", self._load_history)
        graph.add_node("llm_call", self._llm_call)
        graph.add_node("tool_node", self._tool_node)
        graph.add_node("save_messages", self._save_messages)

        # Define edges
        graph.add_edge(START, "load_history")
        graph.add_edge("load_history", "llm_call")
        graph.add_conditional_edges("llm_call", self._should_continue, ["tool_node", "save_messages"])
        graph.add_edge("tool_node", "llm_call")
        graph.add_edge("save_messages", END)

        return graph

    async def compile(self):
        """Compile the agent graph into an executable agent.

        The graph includes integrated message management (load/save/summarize).

        Returns:
            Compiled agent ready for invocation
        """
        from apps.tenant_app_service.agents.graph_checkpointer import get_langgraph_checkpointer

        graph = self.build_graph()
        checkpointer = get_langgraph_checkpointer()
        if checkpointer is None:
            from langgraph.checkpoint.memory import MemorySaver

            checkpointer = MemorySaver()
        return graph.compile(checkpointer=checkpointer, name=self.agent_config.agent_name)
