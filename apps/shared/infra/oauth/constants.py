"""OAuth 2.0 protocol constants shared by infra adapters."""

from __future__ import annotations

from typing import Final

TOKEN_AUTH_METHOD_CLIENT_SECRET_POST: Final = "client_secret_post"
TOKEN_AUTH_METHOD_CLIENT_SECRET_BASIC: Final = "client_secret_basic"

# Intercom Developer Hub — exact hosts only (no suffix matching).
INTERCOM_OAUTH_AUTHORIZE_HOSTS: Final = frozenset(
    {
        "app.intercom.com",
        "app.eu.intercom.com",
        "app.au.intercom.com",
    }
)
INTERCOM_EAGLE_TOKEN_HOSTS: Final = frozenset(
    {
        "api.intercom.io",
        "api.eu.intercom.io",
        "api.au.intercom.io",
    }
)
