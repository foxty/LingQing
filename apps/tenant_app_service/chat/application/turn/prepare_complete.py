"""Chat turn application mixins — composed by ``ChatTurnService``."""

from __future__ import annotations

from uuid import uuid4

from apps.shared.common.exceptions import ResourceNotFoundError
from apps.shared.schemas.user import UserDTO
from apps.tenant_app_service.agents.context import create_thread_id, extract_runtime_context
from apps.tenant_app_service.agents.metrics import session_tracker
from apps.tenant_app_service.chat.application.chat_attachments import pin_chat_media
from apps.tenant_app_service.chat.application.ingress_mapper import build_human_admit_payload
from apps.tenant_app_service.chat.application.turn.admission import guard_thread_turn_start
from apps.tenant_app_service.chat.application.turn.reconcile_before_turn_flow import (
    execute_reconcile_before_new_turn,
)
from apps.tenant_app_service.chat.dtos.content_parts import ArtifactPart, stored_content_parts
from apps.tenant_app_service.chat.schemas import ChatRequest, ChatResponse, Message
from apps.tenant_app_service.chat.streaming import (
    PreparedChatStream,
)


class ChatTurnPrepareCompleteMixin:
    async def prepare_chat_turn(
        self,
        request: ChatRequest,
        current_user: UserDTO,
        access_token: str | None = None,
        *,
        log_label: str = "Chat",
    ) -> PreparedChatStream:
        """Lock, reject concurrent turns, and persist the incoming human message.

        Runs in a short DB transaction; caller should commit by closing the session
        before invoking the agent.
        """
        agent_id = await self._resolve_agent_id(request)
        if request.model_profile_id is not None:
            from apps.shared.llm_providers.service import LLMProviderConfigService

            await LLMProviderConfigService(self.tenant_id, self.db).validate_agent_model_profile(
                request.model_profile_id
            )
        self.logger.info(
            "%s turn prepare tenant=%s agent=%s user_id=%s thread_id=%s",
            log_label,
            self.tenant_id,
            agent_id,
            current_user.id,
            request.thread_id,
        )

        run_id: str | None = None
        run_created_at = None
        trigger_message_id: str | None = None
        invoke_index = 0
        session_id = str(uuid4())
        thread_title: str | None = None

        agent_graph, capability_profile, bound_model_profile_id = await self._get_agent_graph(agent_id, current_user)
        lc_messages = self._convert_to_langchain_messages([request.message])

        tenant = await self.get_tenant_domain()
        config = await self._build_runtime_config(
            tenant=tenant,
            current_user=current_user,
            request=request,
            agent_id=agent_id,
            agent_name=agent_graph.get_name(),
            session_id=session_id,
            access_token=access_token,
            capability_profile=capability_profile,
            bound_model_profile_id=bound_model_profile_id,
        )

        effective_thread_id = request.thread_id or config["configurable"]["thread_id"]
        if request.thread_id:
            await execute_reconcile_before_new_turn(
                self.db,
                self.tenant_id,
                thread_id=effective_thread_id,
                agent_id=agent_id,
            )
        if request.thread_id:
            await guard_thread_turn_start(
                self.db,
                tenant_id=self.tenant_id,
                thread_id=effective_thread_id,
                agent_id=agent_id,
                skip_busy_check=False,
            )

        if request.run_id:
            run_service = self._thread_runs()
            existing_run = await run_service.get_run(request.run_id)
            if not existing_run or existing_run.thread_id != effective_thread_id:
                raise ResourceNotFoundError(f"Agent run {request.run_id} not found")
            run_id = existing_run.id
            run_created_at = existing_run.created_at
            trigger_message_id = existing_run.trigger_message_id
            invoke_index = existing_run.invoke_index
            session_id = existing_run.session_id
            agent_id = existing_run.agent_id
            trigger = await run_service.get_trigger_human_message(effective_thread_id, trigger_message_id)
            artifacts = [
                part.artifact_id
                for part in (stored_content_parts(trigger.message_metadata if trigger else None) or [])
                if isinstance(part, ArtifactPart)
            ]
            lc_messages = await self._inject_selected_artifacts(lc_messages, artifacts, current_user=current_user)
            await run_service.mark_run_running(run_id)
        elif effective_thread_id:
            run_service = self._thread_runs()
            admitted = await build_human_admit_payload(
                self.db,
                request=request,
                user=current_user,
                thread_id=effective_thread_id,
            )
            lc_messages = self._apply_artifact_context(lc_messages, admitted.artifacts)
            agent_ids = request.agent_ids if request.agent_ids is not None else [agent_id]
            thread_title = await self.maybe_auto_generate_thread_title(
                request.message.content.strip() or admitted.content,
                effective_thread_id,
                session_id,
            )
            if thread_title:
                self.logger.info(
                    "Created thread title to '%s' for thread %s",
                    thread_title,
                    effective_thread_id,
                )
            message_id, runs = await run_service.send_human_and_create_runs(
                thread_id=effective_thread_id,
                content=admitted.content,
                agent_ids=agent_ids,
                **({"message_metadata": admitted.metadata} if admitted.metadata else {}),
            )
            if admitted.media_ids:
                await pin_chat_media(
                    self.db,
                    user=current_user,
                    thread_id=effective_thread_id,
                    media_ids=admitted.media_ids,
                    message_id=message_id,
                )
            matching = next((r for r in runs if r.agent_id == agent_id), runs[0] if runs else None)
            if matching:
                run_id = matching.id
                run_created_at = matching.created_at
                trigger_message_id = matching.trigger_message_id
                invoke_index = matching.invoke_index
                session_id = matching.session_id
                await self._thread_runs().mark_run_running(run_id)

        if run_id:
            config = await self._build_runtime_config(
                tenant=tenant,
                current_user=current_user,
                request=request,
                agent_id=agent_id,
                agent_name=agent_graph.get_name(),
                session_id=session_id,
                access_token=access_token,
                capability_profile=capability_profile,
                run_id=run_id,
                trigger_message_id=trigger_message_id,
                invoke_index=invoke_index,
                bound_model_profile_id=bound_model_profile_id,
            )

        return PreparedChatStream(
            session_id=session_id,
            agent_id=agent_id,
            agent_name=agent_graph.get_name(),
            initial_messages=self._build_initial_agent_messages(lc_messages, request),
            thread_title=thread_title,
            run_id=run_id,
            run_created_at=run_created_at,
            trigger_message_id=trigger_message_id,
            invoke_index=invoke_index,
            bound_model_profile_id=bound_model_profile_id,
        )

    async def prepare_chat_stream(
        self,
        request: ChatRequest,
        current_user: UserDTO,
        access_token: str | None = None,
    ) -> PreparedChatStream:
        """Persist setup for a stream turn. Caller should close the DB session after this."""
        return await self.prepare_chat_turn(
            request,
            current_user,
            access_token=access_token,
            log_label="Stream chat",
        )

    async def complete_chat_turn(
        self,
        request: ChatRequest,
        current_user: UserDTO,
        prepared: PreparedChatStream,
        access_token: str | None = None,
    ) -> ChatResponse:
        """Run the agent for a turn prepared by ``prepare_chat_turn``."""
        from apps.tenant_app_service.agents.message_content import normalize_message_content

        agent_id = prepared.agent_id
        session_id = prepared.session_id
        tenant = await self.get_tenant_domain()
        agent_graph, capability_profile, bound_model_profile_id = await self._get_agent_graph(agent_id, current_user)
        if prepared.bound_model_profile_id is not None:
            bound_model_profile_id = prepared.bound_model_profile_id

        config = await self._build_runtime_config(
            tenant=tenant,
            current_user=current_user,
            request=request,
            agent_id=agent_id,
            agent_name=prepared.agent_name,
            session_id=session_id,
            access_token=access_token,
            capability_profile=capability_profile,
            run_id=prepared.run_id,
            trigger_message_id=prepared.trigger_message_id,
            invoke_index=prepared.invoke_index,
            bound_model_profile_id=bound_model_profile_id,
        )
        runtime_ctx = extract_runtime_context(config)

        try:
            if prepared.run_id:
                if await self._run_is_cancelled_in_db(prepared.run_id):
                    from apps.shared.common.exceptions import InternalServiceError

                    raise InternalServiceError("Agent run was cancelled")
                await self._thread_runs().mark_run_running(prepared.run_id)
            async with session_tracker(runtime_ctx):
                result = await agent_graph.ainvoke(
                    {
                        "messages": prepared.initial_messages,
                        "loop_count": 0,
                        "tool_call_counts": {},
                    },
                    config=config,
                )

                last_message = result["messages"][-1]
                content = normalize_message_content(last_message.content)

                if not last_message.additional_kwargs.get("session_id"):
                    last_message.additional_kwargs["session_id"] = session_id

                self.logger.info(
                    "Chat turn completed tenant=%s agent=%s user=%s session=%s",
                    self.tenant_id,
                    agent_id,
                    current_user.username,
                    session_id,
                )

                effective_thread_id = request.thread_id or create_thread_id(current_user.id, self.tenant_id, agent_id)

                return ChatResponse(
                    response=Message(
                        message_id=getattr(last_message, "id", None),
                        role="ai",
                        content=content,
                        agent_id=agent_id,
                        thread_id=effective_thread_id,
                        session_id=session_id,
                    ),
                    agent_id=agent_id,
                    tenant_id=self.tenant_id,
                )
        except Exception as e:
            self.logger.error(
                "Error invoking agent %s for tenant %s: %s",
                agent_id,
                self.tenant_id,
                str(e),
                exc_info=True,
            )
            from apps.shared.common.exceptions import InternalServiceError

            if prepared.run_id:
                await self._thread_runs().mark_run_failed_unless_cancelled(prepared.run_id)
            raise InternalServiceError(f"Error invoking agent: {str(e)}") from e
        finally:
            from apps.tenant_app_service.chat.application.runs.closure import RunClosureRollup, apply_run_closure
            from apps.tenant_app_service.chat.domain.agent_run.closure import RunClosureOutcome

            closure_outcome = RunClosureOutcome.COMPLETED
            if prepared.run_id and await self._run_is_cancelled_in_db(prepared.run_id):
                closure_outcome = RunClosureOutcome.CANCELLED
            await apply_run_closure(
                self._thread_runs(),
                run_id=prepared.run_id,
                outcome=closure_outcome,
                rollup=RunClosureRollup(
                    session_id=session_id,
                    thread_id=request.thread_id or runtime_ctx.thread_id,
                    run_id=prepared.run_id,
                ),
            )
