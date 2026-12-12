"""AUTH_COOKIE_SECURE guard versus APP_PUBLIC_URL (DAI-49 report workspace assets)."""

from __future__ import annotations

import pytest

from apps.config import EnvConfig


def _set_public_url(monkeypatch: pytest.MonkeyPatch, value: str | None) -> None:
    if value is None:
        monkeypatch.delenv("APP_PUBLIC_URL", raising=False)
    else:
        monkeypatch.setenv("APP_PUBLIC_URL", value)


@pytest.mark.parametrize("cookie_secure", [True, False])
def test_http_public_url_does_not_require_cookie_secure(
    monkeypatch: pytest.MonkeyPatch,
    cookie_secure: bool,
) -> None:
    """Local/plain-http stacks keep working whether or not the flag is set."""
    _set_public_url(monkeypatch, "http://localhost:5173")
    monkeypatch.setattr(EnvConfig, "AUTH_COOKIE_SECURE", cookie_secure)
    EnvConfig.validate()


def test_https_public_url_with_cookie_secure_passes(monkeypatch: pytest.MonkeyPatch) -> None:
    _set_public_url(monkeypatch, "https://app.example.com")
    monkeypatch.setattr(EnvConfig, "AUTH_COOKIE_SECURE", True)
    EnvConfig.validate()


@pytest.mark.parametrize("missing_public_url", [None, "", "   "])
def test_https_public_url_unset_does_not_require_cookie_secure(
    monkeypatch: pytest.MonkeyPatch,
    missing_public_url: str | None,
) -> None:
    """Containers that never receive APP_PUBLIC_URL must not fail this specific check."""
    _set_public_url(monkeypatch, missing_public_url)
    monkeypatch.setattr(EnvConfig, "AUTH_COOKIE_SECURE", False)
    EnvConfig.validate()


def test_https_public_url_without_cookie_secure_fails(monkeypatch: pytest.MonkeyPatch) -> None:
    """The upgrade trap: an existing .env has APP_PUBLIC_URL but no AUTH_COOKIE_SECURE."""
    _set_public_url(monkeypatch, "https://app.example.com")
    monkeypatch.setattr(EnvConfig, "AUTH_COOKIE_SECURE", False)
    with pytest.raises(ValueError, match="Invalid environment"):
        EnvConfig.validate()
