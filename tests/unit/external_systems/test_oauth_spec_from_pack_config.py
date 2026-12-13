"""Pack protocol fields flow through OAuthAuthorizationSpec into authorize URL building."""

from __future__ import annotations

from apps.shared.external_systems.api_connector.domain import OAuth2AuthConfig
from apps.shared.external_systems.oauth.flow import ApiConnectorOAuthTarget
from apps.shared.infra.oauth import build_authorize_url


def test_spec_from_connector_config_applies_pack_pkce_exempt_rules():
    config = OAuth2AuthConfig(
        authorize_url="https://app.intercom.com/oauth",
        token_url="https://api.intercom.io/auth/eagle/token",
        client_id="synthetic-client",
        client_secret="secret",
        pkce_exempt_hosts=["app.intercom.com", "app.eu.intercom.com", "app.au.intercom.com"],
        pkce_exempt_path="/oauth",
    )
    spec = ApiConnectorOAuthTarget.spec_from_connector_config(config)
    url = build_authorize_url(
        spec.authorize_url,
        client_id=spec.client_id,
        redirect_uri="https://api.example.test/integrations/oauth/callback",
        state="state-token",
        code_challenge="challenge-token",
        pkce_exempt_hosts=spec.pkce_exempt_hosts,
        pkce_exempt_path=spec.pkce_exempt_path,
    )
    assert "code_challenge" not in url

    evil_spec = ApiConnectorOAuthTarget.spec_from_connector_config(
        OAuth2AuthConfig(
            authorize_url="https://evil-intercom.com/oauth",
            token_url="https://api.intercom.io/auth/eagle/token",
            client_id="synthetic-client",
            client_secret="secret",
            pkce_exempt_hosts=list(config.pkce_exempt_hosts),
            pkce_exempt_path=config.pkce_exempt_path,
        )
    )
    evil_url = build_authorize_url(
        evil_spec.authorize_url,
        client_id=evil_spec.client_id,
        redirect_uri="https://api.example.test/integrations/oauth/callback",
        state="state-token",
        code_challenge="challenge-token",
        pkce_exempt_hosts=evil_spec.pkce_exempt_hosts,
        pkce_exempt_path=evil_spec.pkce_exempt_path,
    )
    assert "code_challenge=" in evil_url
    assert "response_type=code" in evil_url