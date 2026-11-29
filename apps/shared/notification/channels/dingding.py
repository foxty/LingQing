"""DingDing notification channel placeholder."""

from typing import Any

from apps.shared.infra.logging import get_logger
from apps.shared.notification.domain import CHANNEL_DINGDING, NotificationChannelType, NotificationEvent

logger = get_logger(__name__)


class DingDingChannel:
    """DingDing bot webhook adapter."""

    channel_type: NotificationChannelType = CHANNEL_DINGDING

    async def send(self, event: NotificationEvent, channel_config: dict[str, Any]) -> bool:
        logger.info(
            "DingDing channel dispatch placeholder: event_type=%s tenant=%s user=%s",
            event.event_type,
            event.tenant_id,
            event.user_id,
        )
        return True
