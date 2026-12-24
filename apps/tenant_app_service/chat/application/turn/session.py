"""Chat turn application mixins — composed by ``ChatTurnService``."""

from __future__ import annotations

import asyncio

from langchain_core.messages import HumanMessage, SystemMessage

from apps.shared.schemas.user import UserDTO
from apps.tenant_app_service.chat.application.ingress_mapper import artifact_chips, resolve_artifacts
from apps.tenant_app_service.chat.dtos.content_parts import ArtifactPart
from apps.tenant_app_service.chat.thread_memory_rollup_manager import ThreadMemoryRollupManager


class ChatTurnSessionMixin:
    async def _handle_session_end_async(
        self,
        session_id: str,
        thread_id: str,
        *,
        run_id: str | None = None,
    ) -> None:
        """Handle session end asynchronously.

        Creates session summary and checks if thread summary is needed.
        Works for both streaming and non-streaming modes.
        Statistics (tokens, duration, etc.) are tracked separately by Metrics V3.

        Args:
            session_id: Session ID
            thread_id: Thread ID
            run_id: When set, skip summarization until the agent run is terminal
                (e.g. defer while ``awaiting_hitl`` until approve/reject completes).

        Note:
            Creates its own database session to avoid conflicts with router-level
            session lifecycle. The router session is closed immediately after the
            response is sent, but this background task may still be running.
        """
        try:
            from apps.shared.infra.db.session import app_db_session
            from apps.tenant_app_service.chat.application.runs.thread_run_service import ThreadRunService
            from apps.tenant_app_service.chat.domain import run_status_allows_thread_rollup

            # Background tasks must use their own session: the router-level session
            # is closed as soon as the response is sent, which may happen before
            # this task finishes.  app_db_session() commits on clean exit and rolls
            # back on any exception.
            async with app_db_session() as db:
                if run_id:
                    run = await ThreadRunService(db, self.tenant_id).get_run(run_id)
                    if run and not run_status_allows_thread_rollup(run.status):
                        self.logger.info(
                            "Deferred thread roll-up for session %s (run %s status=%s)",
                            session_id,
                            run_id,
                            run.status,
                        )
                        return
                # Cumulative thread summary. The manager commits on success.
                # Pairs still inside the reserved main-line tail are not folded in.
                rollup_manager = ThreadMemoryRollupManager(db, self.tenant_id)
                thread_summary = await rollup_manager.check_and_create_if_needed(thread_id)

                if thread_summary:
                    self.logger.info(f"Created thread summary v{thread_summary.version} for thread {thread_id}")

        except Exception as e:
            self.logger.error(
                f"Failed to handle session end for session {session_id}: {e}",
                exc_info=True,
            )

    async def _inject_selected_artifacts(
        self,
        lc_messages: list,
        artifact_ids: list[int],
        *,
        current_user: UserDTO | None,
    ) -> list:
        """Inject artifact continuity context from artifact record ids (not thread-scoped)."""
        if not artifact_ids or current_user is None:
            return lc_messages
        artifacts = await resolve_artifacts(self.db, current_user, artifact_ids)
        return self._apply_artifact_context(lc_messages, artifacts)

    @staticmethod
    def _apply_artifact_context(lc_messages: list, artifacts: dict[int, tuple[ArtifactPart, str | None]]) -> list:
        if not artifacts:
            return lc_messages
        context_lines = [
            "[Context] The user attached the following artifacts to continue working on:",
        ]
        for artifact, url in artifacts.values():
            if artifact.inaccessible:
                context_lines.append(f"- artifact id={artifact.artifact_id}: not accessible")
            else:
                context_lines.append(
                    f"- Type: {artifact.artifact_type}, Title: {artifact.title}, "
                    f"Artifact id: {artifact.artifact_id}, Resource id: {artifact.resource_id}, "
                    f"URL: {url or 'n/a'}"
                )

        context_lines.append(
            "Use the tools appropriate to each artifact type to inspect or update the underlying resource."
        )
        lc_messages.insert(0, SystemMessage(content="\n".join(context_lines)))
        for msg in reversed(lc_messages):
            if isinstance(msg, HumanMessage):
                msg.additional_kwargs = {
                    **msg.additional_kwargs,
                    "attached_artifacts": artifact_chips([part for part, _ in artifacts.values()]),
                }
                break
        return lc_messages

    def schedule_session_end(
        self,
        session_id: str,
        thread_id: str | None,
        *,
        run_id: str | None = None,
    ) -> None:
        """Schedule cumulative thread roll-up after a turn completes."""
        if not thread_id:
            return
        asyncio.create_task(
            self._handle_session_end_async(
                session_id=session_id,
                thread_id=thread_id,
                run_id=run_id,
            )
        )
