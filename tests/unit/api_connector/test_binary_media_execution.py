"""Binary media handling for API connector HTTP execution."""

from __future__ import annotations

import pytest

from apps.shared.common.exceptions import ValidationError
from apps.shared.external_systems.api_connector.execution import API_CONNECTOR_MAX_BINARY_BYTES, ApiConnectorExecutionService
from apps.shared.external_systems.api_connector.http_body import BinaryHttpBody


@pytest.mark.asyncio
async def test_send_http_request_returns_binary_body_for_declared_binary(monkeypatch):
    payload = b"\x50\x4b\x03\x04fake-xlsx"

    async def _outbound_http_request(**kwargs):
        assert kwargs.get("binary_read_mode") == "force"
        assert kwargs.get("follow_redirects") is False
        return (
            200,
            {"Content-Type": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"},
            payload,
        )

    monkeypatch.setattr(
        "apps.shared.external_systems.api_connector.execution.outbound_http_request",
        _outbound_http_request,
    )
    monkeypatch.setattr(
        "apps.shared.external_systems.api_connector.execution.outbound_profile_for_connector",
        lambda **kwargs: object(),
    )

    service = ApiConnectorExecutionService(tenant_id=1, db_session=object())
    connector = type("C", (), {"allow_internal_traffic": False})()
    status, _, body = await service._send_http_request(
        connector=connector,
        tenant_egress=object(),
        method="GET",
        url="https://www.googleapis.com/drive/v3/files/abc",
        headers={},
        query={"alt": "media"},
        body=None,
        binary_media_download=True,
    )
    assert status == 200
    assert isinstance(body, BinaryHttpBody)
    assert body.data == payload


def test_binary_body_rejects_oversized_payload():
    service = ApiConnectorExecutionService(tenant_id=1, db_session=object())
    with pytest.raises(ValidationError):
        service._binary_body_from_bytes(b"x" * (API_CONNECTOR_MAX_BINARY_BYTES + 1), "application/octet-stream")