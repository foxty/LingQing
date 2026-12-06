"""API request schemas must not accept pack-only OAuth protocol variant fields."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from apps.shared.external_systems.api_connector.schemas import ApiConnectorCreateRequest


@pytest.mark.parametrize(
    "field",
    ["pkce_exempt_hosts", "pkce_exempt_path", "token_minimal_body_hosts", "token_minimal_body_path"],
)
def test_create_request_rejects_pack_only_oauth_variant_fields(field: str):
    value: list[str] | str
    if field.endswith("hosts"):
        value = ["my-idp.example.com"]
    else:
        value = "/oauth"
    payload = {
        "name": "x",
        "base_url": "https://my-idp.example.com",
        "auth_type": "oauth2",
        "credential_mode": "user",
        "schema_source_type": "openapi_url",
        "schema_source_url": "https://my-idp.example.com/openapi.json",
        "auth_config": {
            "auth_method": "oauth2",
            "authorize_url": "https://my-idp.example.com/oauth",
            "token_url": "https://my-idp.example.com/token",
            "client_id": "cid",
            "client_secret": "sec",
            field: value,
        },
    }
    with pytest.raises(ValidationError):
        ApiConnectorCreateRequest(**payload)