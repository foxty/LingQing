"""Validate production agents.yaml platform section against the tool registry."""

from pathlib import Path

from apps.tenant_app_service.agents.platform_tools import (
    build_platform_tool_specs,
    validate_platform_tool_specs,
)
from apps.tenant_app_service.agents.system_agent_config import TOOL_REGISTRY, AgentConfigLoader


def test_production_agents_yaml_platform_tool_specs():
    config_path = Path(__file__).resolve().parents[3] / "config" / "agents.yaml"
    loader = AgentConfigLoader(config_path=str(config_path))
    yaml_config = loader.load_yaml()
    platform = yaml_config.get("platform") or {}
    raw_specs = platform.get("tool_specs") or {}
    merged = build_platform_tool_specs(raw_specs, TOOL_REGISTRY)
    validate_platform_tool_specs(merged, TOOL_REGISTRY, strict_full_catalog=True)
    baseline = platform.get("system_prompt_baseline", "").strip()
    assert baseline
    assert "## Tool Selection & Scripting" in baseline
    assert "## Workspace" in baseline
    assert "## Skills" in baseline


def test_load_agent_one_materializes_tool_limits():
    config_path = Path(__file__).resolve().parents[3] / "config" / "agents.yaml"
    loader = AgentConfigLoader(config_path=str(config_path))
    platform_specs = loader.get_platform_tool_specs()
    config = loader.materialize_system_agent_document(loader.get_system_agent_config(-1) or {})
    by_name = {item["name"]: item for item in config.get("default_tools", [])}

    for tool_name, materialized in by_name.items():
        platform = platform_specs.get(tool_name) or {}
        if "limit" in platform:
            assert materialized["limit"] == platform["limit"], tool_name
        if "cacheable" in platform:
            assert materialized["cacheable"] is platform["cacheable"], tool_name
        if "result_retention" in platform:
            assert materialized["result_retention"] == platform["result_retention"], tool_name
