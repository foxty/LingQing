"""Deliver scheduled agent_run results back to originating Slack threads."""

from __future__ import annotations

from sqlalchemy.ext.asyncio import AsyncSession

from apps.config import get_settings
from apps.shared.infra.logging import get_logger
from apps.tenant_app_service.agent_ingress.slack.client import SlackClientPort, SlackWebClient
from apps.tenant_app_service.agent_ingress.slack.messages import SLACK_SCHEDULED_FAILURE_MESSAGE
from apps.tenant_app_service.agent_ingress.slack.repository import SlackRepository
from apps.tenant_app_service.agent_ingress.slack.slack_turn_reply_delivery import (
    deliver_slack_turn_reply,
    resolve_feedback_message_id,
)
from apps.tenant_app_service.agent_ingress.slack.turn_host_actions import load_open_url_host_actions_for_turn

logger = get_logger(__name__)

__all__ = [
    "SLACK_SCHEDULED_FAILURE_MESSAGE",
    "deliver_scheduled_agent_run_to_slack",
    "slack_delivery_thread_ts",
]


def slack_delivery_thread_ts(external_thread_key: str) -> str | None:
    return external_thread_key or None


async def deliver_scheduled_agent_run_to_slack(
    *,
    tenant_id: int,
    user_id: int,
    origin_thread_id: str | None,
    response_text: str,
    db_session: AsyncSession,
    client: SlackClientPort | None = None,
    message_id: str | None = None,
    session_id: str | None = None,
    run_id: str | None = None,
) -> bool:
    if not origin_thread_id:
        return False

    repo = SlackRepository(db_session)
    link = await repo.get_thread_link_by_chat_thread_id(tenant_id, origin_thread_id)
    if link is None:
        return False

    from sqlalchemy import select

    from apps.shared.infra.db.models import AgentIngressEndpoint

    result = await db_session.execute(select(AgentIngressEndpoint).where(AgentIngressEndpoint.id == link.endpoint_id))
    endpoint = result.scalar_one_or_none()
    if not endpoint or not endpoint.enabled:
        logger.debug(
            "Slack scheduled delivery skip: endpoint missing or disabled tenant=%s user=%s",
            tenant_id,
            user_id,
        )
        return False

    settings = get_settings()
    thread_ts = slack_delivery_thread_ts(link.external_thread_key)
    bot_token = repo.decrypt_bot_token(endpoint)
    slack_client = client or SlackWebClient()

    message_id = await resolve_feedback_message_id(
        db_session,
        message_id=message_id,
        session_id=session_id,
        thread_id=origin_thread_id,
    )

    from apps.tenant_app_service.auth.repository import UserRepository

    requester_role: str | None = None
    membership = await UserRepository(db_session).get_user_membership(tenant_id, user_id)
    if membership is not None:
        requester_role = membership[0].role
    elif response_text and ("](/charts/" in response_text or "](/documents/" in response_text):
        logger.warning(
            "Slack scheduled delivery: no tenant role for user=%s tenant=%s; "
            "secured chart/document images will not upload",
            user_id,
            tenant_id,
        )

    resolved_run_id = run_id
    if resolved_run_id is None and session_id:
        from apps.tenant_app_service.chat.infrastructure.persistence.agent_run_repository import (
            AgentRunRepository,
        )

        run = await AgentRunRepository(db_session).get_by_session_id(session_id)
        if run is not None:
            resolved_run_id = run.id

    open_url_host_actions = await load_open_url_host_actions_for_turn(
        db_session,
        session_id=session_id,
        run_id=resolved_run_id,
    )
    try:
        await deliver_slack_turn_reply(
            client=slack_client,
            bot_token=bot_token,
            channel_id=link.external_channel_id,
            text=response_text,
            message_id=message_id,
            thread_ts=thread_ts,
            db_session=db_session,
            portal_origin=settings.PORTAL_ORIGIN,
            api_origin=settings.TENANT_APP_API_ORIGIN,
            tenant_id=tenant_id,
            requester_user_id=user_id,
            requester_role=requester_role,
            agent_id=endpoint.agent_id,
            open_url_host_actions=open_url_host_actions or None,
        )
        logger.info(
            "Slack scheduled delivery succeeded: tenant=%s user=%s thread=%s channel=%s",
            tenant_id,
            user_id,
            origin_thread_id,
            link.external_channel_id,
        )
        return True
    except Exception:
        logger.exception(
            "Slack scheduled delivery failed: tenant=%s user=%s thread=%s",
            tenant_id,
            user_id,
            origin_thread_id,
        )
        return False
