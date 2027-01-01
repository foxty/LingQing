"""Tenant egress allowlist helpers."""

from __future__ import annotations

import asyncio
import socket
from unittest.mock import AsyncMock, MagicMock, Mock
from uuid import uuid4

import pytest

from apps.shared.common.exceptions import ValidationError
from apps.shared.infra.egress import transport
from apps.shared.infra.egress.profile import IpPolicyTier, OutboundHttpProfile
from apps.shared.infra.llm.transcription import transcribe_audio
from apps.shared.infra.llm.vision_probe import probe_vision_input
from apps.shared.llm_providers.domain import ModelProfileCategory, ResolvedModelConfig
from apps.shared.tenant.egress_policy import (
    TenantEgressConfig,
    host_matches_egress_allowlist,
    normalize_egress_domain_entry,
    outbound_profile_for_tenant_egress,
    prepare_media_outbound_profile,
    tenant_egress_from_config,
)


def test_host_matches_exact_and_suffix():
    allowed = ("jira-api.example.com", ".example.corp")
    assert host_matches_egress_allowlist("jira-api.example.com", allowed)
    assert host_matches_egress_allowlist("tool.example.corp", allowed)
    assert not host_matches_egress_allowlist("evil.example.com", allowed)


def test_normalize_egress_domain_entry_rejects_url():
    with pytest.raises(ValidationError):
        normalize_egress_domain_entry("https://bad.example.com/path")


def test_tenant_egress_from_config():
    cfg = tenant_egress_from_config(
        {
            "egress": {
                "internal_connectors_enabled": True,
                "allowed_destination_domains": ["Jira.Example.COM"],
            }
        }
    )
    assert cfg.internal_connectors_enabled is True
    assert cfg.allowed_destination_domains == ("jira.example.com",)


def test_assert_host_allowed_when_enabled():
    cfg = TenantEgressConfig(
        internal_connectors_enabled=True,
        allowed_destination_domains=("jira.internal",),
    )
    cfg.assert_host_allowed("jira.internal")
    with pytest.raises(ValidationError):
        cfg.assert_host_allowed("other.internal")


def test_outbound_profile_for_tenant_egress_public_by_default():
    assert outbound_profile_for_tenant_egress(TenantEgressConfig()) == OutboundHttpProfile()


def test_outbound_profile_for_tenant_egress_internal_when_enabled():
    profile = outbound_profile_for_tenant_egress(
        TenantEgressConfig(internal_connectors_enabled=True, allowed_destination_domains=("stt.internal",))
    )
    assert profile.ip_policy_tier == IpPolicyTier.INTERNAL
    assert profile.internal_gate is not None
    assert profile.internal_gate.domain_rules == ("stt.internal",)


def _stub_successful_media_http(monkeypatch):
    connector = Mock(return_value=AsyncMock())
    client = MagicMock()
    request = MagicMock()
    client.return_value.__aenter__.return_value.request = request
    response = request.return_value.__aenter__.return_value
    response.status = 200
    response.headers = {}
    response.text = AsyncMock(return_value="")
    response.json = AsyncMock(
        return_value={"text": "spoken", "duration": 0.1, "choices": [{"message": {"content": "blue"}}]}
    )
    monkeypatch.setattr(transport, "aiohttp_connector_for_target", connector)
    monkeypatch.setattr(transport.aiohttp, "ClientSession", client)
    return request


def _speech_model(api_base: str) -> ResolvedModelConfig:
    return ResolvedModelConfig(
        profile_id=1,
        profile_name="speech",
        category=ModelProfileCategory.STT,
        model_id="test-stt",
        params=None,
        provider_id=1,
        provider_display_name="Test provider",
        provider_type="openai-compatible",
        provider_preset_key=None,
        api_base=api_base,
        api_key=uuid4().hex,
    )


@pytest.mark.asyncio
async def test_prepare_media_outbound_profile_rejects_loopback():
    with pytest.raises(ValidationError, match="127.0.0.1"):
        await prepare_media_outbound_profile("http://127.0.0.1:11434/v1", TenantEgressConfig())
    with pytest.raises(ValidationError, match="localhost"):
        await prepare_media_outbound_profile("http://localhost:11434/v1", TenantEgressConfig())


@pytest.mark.asyncio
async def test_prepare_media_outbound_profile_blocks_hostname_resolving_to_loopback(monkeypatch):
    async def fake_getaddrinfo(host, port, type=0, proto=0):
        del host, type, proto
        return [(socket.AF_INET, socket.SOCK_STREAM, socket.IPPROTO_TCP, "", ("127.0.0.1", port))]

    monkeypatch.setattr(asyncio.get_running_loop(), "getaddrinfo", fake_getaddrinfo)
    with pytest.raises(ValidationError, match="restricted"):
        await prepare_media_outbound_profile("http://speech.internal:11434/v1", TenantEgressConfig())


@pytest.mark.asyncio
async def test_prepare_media_outbound_profile_keeps_restricted_address_generic():
    with pytest.raises(ValidationError, match="restricted") as error:
        await prepare_media_outbound_profile("http://169.254.169.254/v1", TenantEgressConfig())
    assert "127.0.0.1" not in str(error.value)
    assert "localhost" not in str(error.value)


@pytest.mark.asyncio
async def test_media_private_host_requires_internal_destinations():
    api_base = "http://10.0.0.8/v1"
    profile = await prepare_media_outbound_profile(api_base, TenantEgressConfig())
    with pytest.raises(ValidationError, match="private network"):
        await transcribe_audio(_speech_model(api_base), b"synthetic bytes", "sample.wav", "audio/wav", profile=profile)
    with pytest.raises(ValidationError, match="private network"):
        await probe_vision_input(api_base=api_base, api_key=uuid4().hex, model_id="test-vision", profile=profile)


@pytest.mark.asyncio
async def test_media_private_host_requires_allowed_hosts():
    api_base = "http://10.0.0.8/v1"
    egress = TenantEgressConfig(internal_connectors_enabled=True, allowed_destination_domains=("other.internal",))
    profile = await prepare_media_outbound_profile(api_base, egress)
    with pytest.raises(ValidationError, match="Allowed hosts"):
        await transcribe_audio(_speech_model(api_base), b"synthetic bytes", "sample.wav", "audio/wav", profile=profile)
    with pytest.raises(ValidationError, match="Allowed hosts"):
        await probe_vision_input(api_base=api_base, api_key=uuid4().hex, model_id="test-vision", profile=profile)


@pytest.mark.asyncio
async def test_media_public_host_skips_allowed_hosts(monkeypatch):
    api_base = "http://93.184.216.34/v1"
    request = _stub_successful_media_http(monkeypatch)
    egress = TenantEgressConfig(internal_connectors_enabled=True, allowed_destination_domains=("other.internal",))
    profile = await prepare_media_outbound_profile(api_base, egress)
    text, _duration = await transcribe_audio(
        _speech_model(api_base), b"synthetic bytes", "sample.wav", "audio/wav", profile=profile
    )
    await probe_vision_input(api_base=api_base, api_key=uuid4().hex, model_id="test-vision", profile=profile)
    assert text == "spoken"
    assert request.call_count == 2


@pytest.mark.asyncio
async def test_media_private_host_succeeds_when_listed(monkeypatch):
    api_base = "http://10.0.0.8/v1"
    request = _stub_successful_media_http(monkeypatch)
    egress = TenantEgressConfig(internal_connectors_enabled=True, allowed_destination_domains=("10.0.0.8",))
    profile = await prepare_media_outbound_profile(api_base, egress)
    text, _duration = await transcribe_audio(
        _speech_model(api_base), b"synthetic bytes", "sample.wav", "audio/wav", profile=profile
    )
    await probe_vision_input(api_base=api_base, api_key=uuid4().hex, model_id="test-vision", profile=profile)
    assert text == "spoken"
    assert request.call_count == 2
