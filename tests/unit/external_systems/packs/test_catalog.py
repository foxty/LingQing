"""Builtin and synthetic API connector pack manifest catalog tests."""

from pathlib import Path

import pytest

from apps.shared.common.exceptions import ValidationError
from apps.shared.external_systems.packs.catalog import IntegrationPackCatalog
from apps.shared.external_systems.packs.loader import ApiConnectorPackCatalog
from apps.shared.external_systems.packs.schemas import ApiConnectorPackManifest


def test_pack_catalog_loads_minimal_manifest(tmp_path: Path):
    (tmp_path / "test-chat-user.yaml").write_text(
        """
pack_id: test-chat-user
version: 1.2.0
connector:
  name: Test Chat
  base_url: https://api.example.test
oauth:
  authorize_url: https://auth.example.test/authorize
  token_url: https://auth.example.test/token
operations:
  - method: POST
    path: /messages.search
    operation_id: test_search_messages
    summary: Search synthetic messages.
    request_schema: {type: object}
    response_schema: {type: object}
""",
        encoding="utf-8",
    )

    manifest = ApiConnectorPackCatalog(tmp_path).get("test-chat-user")

    assert manifest.pack_ref == "test-chat-user@1"
    assert manifest.connector.credential_mode == "user"
    assert manifest.execution_rules.default_request_encoding == "json"


def test_builtin_slack_pack_is_curated_for_user_oauth():
    manifest = ApiConnectorPackCatalog().get("slack-user")

    assert manifest.connector.auth_type == "oauth2"
    assert manifest.oauth.scope_param == "user_scope"
    assert manifest.oauth.token_response_path == "authed_user"
    assert manifest.execution_rules.success_json_path == "ok"
    assert manifest.agent_instructions is not None
    assert "permalinks" in manifest.agent_instructions
    assert "10–20" in manifest.agent_instructions
    assert "body_truncated" in manifest.agent_instructions
    assert "users.conversations" in manifest.agent_instructions
    assert manifest.version == "1.2.0"
    assert set(manifest.oauth.scopes) >= {
        "search:read",
        "users:read",
        "users:read.email",
        "files:read",
    }
    assert {operation.operation_id for operation in manifest.operations} == {
        "slack_search_messages",
        "slack_list_conversations",
        "slack_conversation_info",
        "slack_conversation_history",
        "slack_conversation_replies",
        "slack_conversation_members",
        "slack_user_info",
        "slack_user_lookup_by_email",
        "slack_users_list",
        "slack_users_conversations",
        "slack_file_info",
        "slack_get_message_permalink",
    }


def test_builtin_github_pack_is_read_only_and_curated_for_user_oauth():
    manifest = ApiConnectorPackCatalog().get("github-user")

    assert manifest.pack_ref == "github-user@1"
    assert manifest.connector.base_url == "https://api.github.com"
    assert manifest.connector.credential_mode == "user"
    assert set(manifest.oauth.scopes) == {"repo", "read:user", "user:email"}
    assert manifest.execution_rules.default_request_encoding == "json"
    assert manifest.agent_instructions is not None
    assert "read-only" in manifest.agent_instructions
    assert {operation.method for operation in manifest.operations} == {"GET"}
    assert {operation.operation_id for operation in manifest.operations} == {
        "github_get_authenticated_user",
        "github_list_user_repositories",
        "github_search_repositories",
        "github_search_issues_and_pull_requests",
        "github_get_repository",
        "github_list_repository_issues",
        "github_get_issue",
        "github_list_issue_comments",
        "github_list_pull_requests",
        "github_get_pull_request",
    }


def test_builtin_google_drive_pack_uses_google_oauth_and_read_paths():
    manifest = ApiConnectorPackCatalog().get("google-drive-user")

    assert manifest.oauth.authorize_url == "https://accounts.google.com/o/oauth2/v2/auth"
    assert manifest.oauth.scopes == ["https://www.googleapis.com/auth/drive.readonly"]
    assert {operation.method for operation in manifest.operations} == {"GET"}
    assert "google_drive_list_files" in {op.operation_id for op in manifest.operations}


def test_builtin_gmail_pack_is_read_only_get_operations():
    manifest = ApiConnectorPackCatalog().get("gmail-user")

    assert manifest.connector.base_url == "https://gmail.googleapis.com/gmail/v1"
    assert manifest.oauth.scopes == ["https://www.googleapis.com/auth/gmail.readonly"]
    assert manifest.oauth.extra_authorize_params == {
        "access_type": "offline",
        "prompt": "consent",
    }
    assert {operation.method for operation in manifest.operations} == {"GET"}


def test_builtin_google_calendar_pack_covers_events_calendar_list_and_freebusy():
    manifest = ApiConnectorPackCatalog().get("google-calendar-user")

    assert manifest.connector.base_url == "https://www.googleapis.com/calendar/v3"
    assert manifest.version == "1.1.0"
    assert manifest.oauth.extra_authorize_params["access_type"] == "offline"
    assert manifest.oauth.scopes == ["https://www.googleapis.com/auth/calendar.readonly"]
    assert manifest.agent_instructions is not None
    assert "freebusy" in manifest.agent_instructions.lower()
    ids = {op.operation_id for op in manifest.operations}
    assert ids == {
        "google_calendar_list_calendars",
        "google_calendar_get_calendar",
        "google_calendar_list_events",
        "google_calendar_get_event",
        "google_calendar_query_freebusy",
    }
    freebusy = next(op for op in manifest.operations if op.operation_id == "google_calendar_query_freebusy")
    assert freebusy.method == "POST"
    assert freebusy.path == "/freeBusy"


def test_builtin_intercom_pack_uses_eagle_oauth_and_read_operations():
    manifest = ApiConnectorPackCatalog().get("intercom")

    assert manifest.pack_ref == "intercom@1"
    assert manifest.icon_key == "intercom"
    assert manifest.connector.base_url == "https://api.intercom.io"
    assert manifest.connector.base_url_overridable is True
    assert manifest.oauth.authorize_url == "https://app.intercom.com/oauth"
    assert manifest.oauth.token_url == "https://api.intercom.io/auth/eagle/token"
    assert manifest.oauth.authorize is not None
    assert manifest.oauth.authorize.pkce_exempt_path == "/oauth"
    assert "app.intercom.com" in manifest.oauth.authorize.pkce_exempt_hosts
    assert manifest.oauth.token is not None
    assert manifest.oauth.token.minimal_body_path == "/auth/eagle/token"
    assert "api.intercom.io" in manifest.oauth.token.minimal_body_hosts
    assert manifest.oauth.scopes == []
    assert {operation.method for operation in manifest.operations} <= {"GET", "POST"}
    assert {operation.operation_id for operation in manifest.operations} == {
        "intercom_identify_admin",
        "intercom_list_contacts",
        "intercom_get_contact",
        "intercom_search_contacts",
        "intercom_list_conversations",
        "intercom_get_conversation",
        "intercom_list_companies",
        "intercom_get_company",
        "intercom_list_tickets",
        "intercom_get_ticket",
    }


def test_builtin_google_workspace_directory_pack_lists_rooms_and_buildings():
    manifest = ApiConnectorPackCatalog().get("google-workspace-directory")

    assert manifest.pack_ref == "google-workspace-directory@1"
    assert manifest.connector.base_url == "https://admin.googleapis.com/admin/directory/v1"
    assert manifest.connector.credential_mode == "user"
    assert manifest.oauth.scopes == [
        "https://www.googleapis.com/auth/admin.directory.resource.calendar.readonly",
    ]
    assert {operation.operation_id for operation in manifest.operations} == {
        "google_workspace_directory_list_calendar_resources",
        "google_workspace_directory_get_calendar_resource",
        "google_workspace_directory_list_buildings",
    }


def test_builtin_monday_pack_exposes_graphql_post():
    manifest = ApiConnectorPackCatalog().get("monday-user")

    assert manifest.connector.base_url == "https://api.monday.com"
    assert manifest.oauth.authorize_url == "https://auth.monday.com/oauth2/authorize"
    assert manifest.oauth.token_url == "https://auth.monday.com/oauth_ms/oauth/token"
    assert len(manifest.operations) == 1
    assert manifest.operations[0].operation_id == "monday_graphql"
    assert manifest.operations[0].method == "POST"
    assert manifest.operations[0].path == "/v2"


def test_api_connector_catalog_satisfies_integration_pack_catalog_port():
    catalog: IntegrationPackCatalog[ApiConnectorPackManifest] = ApiConnectorPackCatalog()
    manifest = catalog.get("slack-user")
    assert manifest.pack_id == "slack-user"


def test_pack_manifest_icon_key_derives_from_pack_id():
    catalog = ApiConnectorPackCatalog()
    assert catalog.get("slack-user").icon_key == "slack"
    assert catalog.get("google-calendar-user").icon_key == "google-calendar"
    assert catalog.get("grafana").icon_key == "grafana"

    for manifest in catalog.list():
        assert manifest.icon_key.strip(), manifest.pack_id


def test_builtin_grafana_pack_uses_bearer_and_overridable_base_url():
    manifest = ApiConnectorPackCatalog().get("grafana")

    assert manifest.connector.auth_type == "bearer"
    assert manifest.connector.credential_mode == "shared"
    assert manifest.connector.base_url_overridable is True
    assert manifest.oauth is None
    assert {op.operation_id for op in manifest.operations} == {
        "grafana_search",
        "grafana_get_dashboard",
        "grafana_list_datasources",
        "grafana_get_datasource",
        "grafana_alert_rules",
        "grafana_active_alerts",
        "grafana_list_annotations",
        "grafana_ds_query",
    }


def test_builtin_newrelic_pack_uses_api_key_header():
    manifest = ApiConnectorPackCatalog().get("newrelic")

    assert manifest.connector.auth_type == "api_key"
    assert manifest.api_key is not None
    assert manifest.api_key.key_name == "Api-Key"
    assert manifest.connector.base_url_overridable is True
    assert {op.operation_id for op in manifest.operations} == {
        "newrelic_list_accounts",
        "newrelic_entity_search",
        "newrelic_nrql_query",
        "newrelic_issues_list",
        "newrelic_nerdgraph",
    }


def test_non_oauth_pack_manifest_rejects_oauth_section(tmp_path: Path):
    (tmp_path / "bad-pack.yaml").write_text(
        """
pack_id: bad-pack
version: 1.0.0
connector:
  name: Bad
  base_url: https://api.example.test
  auth_type: bearer
oauth:
  authorize_url: https://auth.example.test/authorize
  token_url: https://auth.example.test/token
operations:
  - method: GET
    path: /health
    operation_id: bad_health
    summary: Health
    request_schema: {type: object}
    response_schema: {type: object}
""",
        encoding="utf-8",
    )
    with pytest.raises(ValidationError):
        ApiConnectorPackCatalog(tmp_path).get("bad-pack")