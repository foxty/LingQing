from apps.shared.external_systems.api_connector.domain import OAuth2AuthConfig
from apps.shared.external_systems.oauth.flow import ApiConnectorOAuthTarget
from apps.shared.infra.oauth.authorize_extras import (
    GOOGLE_OAUTH_OFFLINE_AUTHORIZE_PARAMS,
    resolve_extra_authorize_params,
)


def test_resolve_extra_authorize_params_uses_configured_when_present():
    configured = {"access_type": "offline", "prompt": "consent"}
    assert resolve_extra_authorize_params("https://accounts.google.com/o/oauth2/v2/auth", configured) == configured


def test_resolve_extra_authorize_params_defaults_for_google_authorize_url():
    assert (
        resolve_extra_authorize_params(
            "https://accounts.google.com/o/oauth2/v2/auth",
            None,
        )
        == GOOGLE_OAUTH_OFFLINE_AUTHORIZE_PARAMS
    )


def test_resolve_extra_authorize_params_absent_for_other_providers():
    assert resolve_extra_authorize_params("https://github.com/login/oauth/authorize", None) is None


def test_api_connector_oauth_spec_includes_google_offline_params_without_stored_extras():
    spec = ApiConnectorOAuthTarget.spec_from_connector_config(
        OAuth2AuthConfig(
            authorize_url="https://accounts.google.com/o/oauth2/v2/auth",
            token_url="https://oauth2.googleapis.com/token",
            client_id="synthetic-client",
            client_secret="synthetic-secret",
            scopes=["https://www.googleapis.com/auth/gmail.readonly"],
        )
    )
    assert spec.extra_authorize_params == GOOGLE_OAUTH_OFFLINE_AUTHORIZE_PARAMS