"""Vendor-specific default query parameters for OAuth authorize URLs."""

from __future__ import annotations

from collections.abc import Mapping

# Google only returns refresh tokens with offline access (and often needs consent on (re)connect).
GOOGLE_OAUTH_OFFLINE_AUTHORIZE_PARAMS: dict[str, str] = {
    "access_type": "offline",
    "prompt": "consent",
}


def _google_offline_authorize_params(authorize_url: str) -> dict[str, str] | None:
    if "accounts.google.com" in (authorize_url or "").lower():
        return dict(GOOGLE_OAUTH_OFFLINE_AUTHORIZE_PARAMS)
    return None


def resolve_extra_authorize_params(
    authorize_url: str,
    configured: Mapping[str, str] | None,
) -> dict[str, str] | None:
    """Resolve authorize URL extras: explicit connector/pack config, then infra vendor defaults."""
    if configured:
        return dict(configured)
    return _google_offline_authorize_params(authorize_url)
