"""Unit tests for SSO outbound URL policy."""

import pytest

from apps.shared.common.exceptions import ValidationError
from apps.tenant_app_service.sso.outbound_url import (
    validate_provider_config_urls,
    validate_sso_outbound_url_config,
)


def test_issuer_requires_https():
    with pytest.raises(ValidationError) as exc:
        validate_sso_outbound_url_config("http://idp.example", field="issuer")
    assert exc.value.details.get("code") == "SSO_HTTPS_REQUIRED"


@pytest.mark.parametrize(
    "url",
    [
        "https://127.0.0.1/jwks",
        "https://169.254.169.254/latest/meta-data",
        "https://10.0.0.1/token",
    ],
)
def test_explicit_endpoints_reject_private_hosts(url: str):
    field = "token_endpoint" if "token" in url else "jwks_uri"
    with pytest.raises(ValidationError) as exc:
        validate_sso_outbound_url_config(url, field=field)
    assert exc.value.details.get("code") == "SSO_OUTBOUND_URL_BLOCKED"


def test_provider_config_rejects_http_issuer():
    with pytest.raises(ValidationError):
        validate_provider_config_urls({"issuer": "http://127.0.0.1:8080", "client_id": "c"})


def test_provider_config_accepts_public_https_issuer():
    validate_provider_config_urls(
        {
            "issuer": "https://accounts.google.com",
            "client_id": "c",
            "jwks_uri": "https://accounts.google.com/.well-known/jwks.json",
        }
    )


def test_provider_config_rejects_private_jwks_override():
    with pytest.raises(ValidationError):
        validate_provider_config_urls(
            {
                "issuer": "https://idp.example",
                "client_id": "c",
                "jwks_uri": "https://127.0.0.1/jwks",
            }
        )