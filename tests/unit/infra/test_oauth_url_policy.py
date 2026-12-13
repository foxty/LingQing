"""OAuth URL host/path protocol matching (exact host sets, no suffix matching)."""

from __future__ import annotations

import pytest

from apps.shared.infra.oauth.authorize import build_authorize_url
from apps.shared.infra.oauth.url_policy import http_url_matches_allowed_host_and_path

_INTERCOM_AUTHORIZE_HOSTS = (
    "app.intercom.com",
    "app.eu.intercom.com",
    "app.au.intercom.com",
)
_INTERCOM_AUTHORIZE_PATH = "/oauth"


@pytest.mark.parametrize(
    ("url", "expected"),
    [
        ("https://app.intercom.com/oauth", True),
        ("https://evil-intercom.com/oauth", False),
        ("https://notintercom.com/oauth", False),
        ("https://intercom.com.evil.tld/oauth", False),
    ],
)
def test_pkce_exempt_host_path_exact_match(url: str, expected: bool):
    assert (
        http_url_matches_allowed_host_and_path(
            url,
            allowed_hosts=_INTERCOM_AUTHORIZE_HOSTS,
            allowed_path=_INTERCOM_AUTHORIZE_PATH,
        )
        is expected
    )


def test_build_authorize_url_omits_pkce_only_for_exact_intercom_host():
    url = build_authorize_url(
        "https://app.intercom.com/oauth",
        client_id="synthetic-client",
        redirect_uri="https://api.example.test/integrations/oauth/callback",
        state="state-token",
        code_challenge="challenge-token",
        pkce_exempt_hosts=_INTERCOM_AUTHORIZE_HOSTS,
        pkce_exempt_path=_INTERCOM_AUTHORIZE_PATH,
    )
    assert "code_challenge" not in url
    assert "response_type" not in url

    attacker = build_authorize_url(
        "https://evil-intercom.com/oauth",
        client_id="synthetic-client",
        redirect_uri="https://api.example.test/integrations/oauth/callback",
        state="state-token",
        code_challenge="challenge-token",
        pkce_exempt_hosts=_INTERCOM_AUTHORIZE_HOSTS,
        pkce_exempt_path=_INTERCOM_AUTHORIZE_PATH,
    )
    assert "code_challenge=" in attacker
    assert "response_type=code" in attacker