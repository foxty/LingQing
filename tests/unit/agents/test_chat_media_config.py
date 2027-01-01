from dataclasses import replace

from apps.shared.llm_providers.domain import ModelProfileCategory, ResolvedModelConfig
from apps.shared.llm_providers.input_modalities import model_input_modalities
from apps.shared.media_processing.validation import upload_accept_attribute
from apps.tenant_app_service.agent_catalog.domain import (
    MULTIMEDIA_TOOL_NAMES,
    chat_media_enabled_for_effective_tools,
    chat_media_upload_kinds_for_effective_tools,
    derive_tool_names,
)
from apps.tenant_app_service.agents.agent_config import AgentConfig
from apps.tenant_app_service.agents.system_agent_config import get_config_loader

_MEDIA_TOOLS = [{"name": name} for name in MULTIMEDIA_TOOL_NAMES]


def test_derive_tool_names_always_includes_chat_media_tools():
    names = derive_tool_names(
        skills=[],
        knowledge_base_ids=[],
        data_source_ids=[],
        api_connector_ids=[],
        platform_capabilities=[],
    )
    assert set(MULTIMEDIA_TOOL_NAMES) <= set(names)


def test_chat_media_enabled_follows_effective_allowlist():
    assert chat_media_enabled_for_effective_tools(list(MULTIMEDIA_TOOL_NAMES))
    assert not chat_media_enabled_for_effective_tools(["search_documents"])


def test_chat_media_upload_kinds_follow_parse_tools_only():
    kinds = chat_media_upload_kinds_for_effective_tools(["parse_document", "list_thread_media"])
    assert kinds == ("file",)
    accept = upload_accept_attribute(kinds=kinds)
    assert ".pdf" in accept
    assert "image/png" not in accept
    audio_accept = upload_accept_attribute(kinds=("audio",))
    assert ".mp4" in audio_accept
    assert ".webm" in audio_accept
    assert "video/mp4" in audio_accept


def test_system_agent_one_materializes_media_tools_from_default_tools():
    config = get_config_loader().get_system_agent_config(-1)
    assert config is not None
    tool_names = {entry["name"] if isinstance(entry, dict) else entry for entry in config.get("default_tools", [])}
    assert set(MULTIMEDIA_TOOL_NAMES) <= tool_names


def test_chat_media_tools_require_explicit_default_tools():
    default_agent = AgentConfig({"agent_id": -1, "default_tools": _MEDIA_TOOLS})
    disabled_agent = AgentConfig({"agent_id": -1, "default_tools": [{"name": "run_bash_script"}]})
    assert {"list_thread_media", "parse_image", "parse_audio", "parse_document"} <= {
        tool.name for tool in default_agent.get_tools()
    }
    assert {tool.name for tool in disabled_agent.get_tools()} == {"run_bash_script"}


def test_chat_media_tools_stay_bound_without_trigger_message(agent_runtime):
    """Media tools are allowlist-driven, not gated on the current human upload turn."""
    assert agent_runtime.trigger_message_id is None
    default_agent = AgentConfig({"agent_id": -1, "default_tools": _MEDIA_TOOLS})
    tool_names = {tool.name for tool in default_agent.get_tools([], agent_runtime)}
    assert set(MULTIMEDIA_TOOL_NAMES) <= tool_names


def test_image_input_is_explicit_or_matched_to_provider_and_model():
    model = ResolvedModelConfig(
        profile_id=1,
        profile_name="test_profile",
        category=ModelProfileCategory.LLM,
        model_id="test_model",
        params=None,
        provider_id=2,
        provider_display_name="test_provider",
        provider_type="openai-compatible",
        provider_preset_key=None,
        api_base="https://example.invalid",
        api_key="",
    )
    assert model_input_modalities(model) == ["text"]
    assert model_input_modalities(replace(model, params={"input_modalities": ["text", "image"]})) == ["text", "image"]
