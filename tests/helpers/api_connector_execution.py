"""Test helpers for ApiConnectorExecutionService HTTP mocking."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Any

from apps.shared.external_systems.api_connector.execution import ApiConnectorExecutionService

SendHttpHandler = Callable[..., Awaitable[tuple[int, dict[str, str], Any]]]


def patch_send_http_request(
    monkeypatch,
    handler: SendHttpHandler | None = None,
    *,
    default_status: int = 200,
    default_headers: dict[str, str] | None = None,
    default_body: Any = None,
) -> None:
    """Monkeypatch ``_send_http_request``; accepts extra kwargs for forward compatibility."""

    async def _fake_send(self, **kwargs: Any) -> tuple[int, dict[str, str], Any]:
        if handler is not None:
            return await handler(self, **kwargs)
        return (
            default_status,
            default_headers or {},
            default_body if default_body is not None else {"ok": True},
        )

    monkeypatch.setattr(ApiConnectorExecutionService, "_send_http_request", _fake_send)