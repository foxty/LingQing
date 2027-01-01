"""Outbound Slack Web API and bounded file download."""

from apps.tenant_app_service.agent_ingress.slack.client.api_errors import slack_response_dict
from apps.tenant_app_service.agent_ingress.slack.client.file_download import (
    SlackDownloadedFile,
    SlackFileDownloadError,
    download_slack_file,
)
from apps.tenant_app_service.agent_ingress.slack.client.web import (
    SlackClientPort,
    SlackWebClient,
    wait_for_slack_file_ready,
)

# Backward-compatible alias used by markdown_delivery and unit tests.
_slack_response_dict = slack_response_dict

__all__ = [
    "SlackClientPort",
    "SlackDownloadedFile",
    "SlackFileDownloadError",
    "SlackWebClient",
    "_slack_response_dict",
    "download_slack_file",
    "slack_response_dict",
    "wait_for_slack_file_ready",
]
