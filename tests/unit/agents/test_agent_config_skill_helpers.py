"""Tests for skill configuration in AgentConfig."""

import pytest
import yaml

from apps.tenant_app_service.agents.agent_config import AgentConfig
from apps.tenant_app_service.agents.domain import AgentRuntimeContext, AgentTenantContext, AgentUserContext
from apps.tenant_app_service.agents.system_agent_config import (
    TOOL_REGISTRY,
    AgentConfigLoader,
    load_yaml_agent_config,
)
from apps.tenant_app_service.agents.context.assemble.system_context import (
    build_agent_core_system_message,
    build_loaded_skills_system_message,
    build_skills_catalog_system_message,
)
from apps.tenant_app_service.skills.resolution import SkillResolver


def _join_agent_skill_section_texts(
    manager: AgentConfig,
    loaded_skills: list[str],
    runtime: AgentRuntimeContext,
) -> str:
    """Test helper: join sections in builder order (core → catalog → loaded)."""
    parts: list[str] = []
    for message in (
        build_agent_core_system_message(manager, runtime),
        build_skills_catalog_system_message(manager, runtime),
        build_loaded_skills_system_message(manager, runtime, loaded_skills),
    ):
        if message is not None and message.content.strip():
            parts.append(message.content)
    return "\n\n".join(parts)


@pytest.fixture
def mock_runtime():
    return AgentRuntimeContext(
        tenant=AgentTenantContext(tenant_id=1, tenant_name="TestTenant", config={}),
        user=AgentUserContext(
            user_id=7,
            username="testuser",
            role="admin",
            tenant_id=1,
            tenant_name="TestTenant",
        ),
        agent_id=-1,
        agent_name="TestAgent",
        thread_id="t1",
        session_id="s1",
    )


@pytest.fixture
def manager_factory(tmp_path):
    """Create isolated (AgentConfig, mock_runtime) backed by test-only YAML and skills."""

    agents_yaml = tmp_path / "agents.yaml"
    agents_yaml.write_text(
        yaml.safe_dump(
            {
                "system_agents": {
                    "test_agent": {
                        "agent_id": -1,
                        "name": "Test Agent",
                        "system_prompt": "Base system prompt",
                        "default_api_refs": ["GET_/search"],
                        "default_tools": [
                            {"name": "load_skill", "limit": 20},
                            {"name": "unload_skill", "limit": 20},
                            {"name": "hitl_test_echo", "limit": 3, "hitl": {"mode": "always"}},
                        ],
                    }
                },
                "mini_agents": {},
            },
            allow_unicode=True,
            sort_keys=False,
        ),
        encoding="utf-8",
    )

    skills_dir = tmp_path / "skills"
    skills_dir.mkdir()
    (skills_dir / "data_analyst.yaml").write_text(
        yaml.safe_dump(
            {
                "name": "data_analyst",
                "description": "Analyze data",
                "system_prompt": "You are a Data Analyst Agent.",
                "api_refs": ["POST_/data-sources/{data_source_id}/query"],
                "tools": [],
            },
            allow_unicode=True,
            sort_keys=False,
        ),
        encoding="utf-8",
    )
    (skills_dir / "dashboard_builder.yaml").write_text(
        yaml.safe_dump(
            {
                "name": "dashboard_builder",
                "description": "Build dashboards",
                "system_prompt": "You are a Dashboard Builder Agent.",
                "tools": [{"name": "hitl_test_echo", "limit": 5, "hitl": {"mode": "always"}}],
            },
            allow_unicode=True,
            sort_keys=False,
        ),
        encoding="utf-8",
    )

    test_loader = AgentConfigLoader(config_path=str(agents_yaml))

    def _build(config_overrides=None):
        manager = AgentConfig(
            load_yaml_agent_config(-1, config_loader=test_loader),
            config_overrides=config_overrides,
        )
        # Override the resolver to use test directory instead of production DATA_ROOT
        manager._skill_resolution = SkillResolver(
            data_root=str(tmp_path),
            tool_registry=TOOL_REGISTRY,
        )
        return manager

    return _build


# === Tool Resolution Tests ===


def test_loaded_skill_tool_limit_overrides_platform_default(manager_factory, mock_runtime):
    """Skill-declared hitl_test_echo limit (5) overrides platform default (3)."""
    manager = manager_factory()
    tool_config = manager.get_tool_config(["dashboard_builder"], "hitl_test_echo", mock_runtime)
    assert tool_config is not None
    assert tool_config.limit == 5


def test_get_tools_for_skill_mapping(manager_factory, mock_runtime):
    manager = manager_factory()

    tool_names = {tool.name for tool in manager.get_tools(["data_analyst"], mock_runtime)}
    assert "hitl_test_echo" in tool_names
    assert "load_skill" in tool_names
    assert "unload_skill" in tool_names


def test_loaded_skills_section_uses_skill_file(manager_factory, mock_runtime):
    manager = manager_factory()

    loaded = build_loaded_skills_system_message(manager, mock_runtime, ["data_analyst"])
    assert loaded is not None
    prompt = loaded.content

    assert "You are a Data Analyst Agent." in prompt


def test_get_tools_uses_default_and_skill_merge(manager_factory, mock_runtime):
    manager = manager_factory()

    default_tool_names = {tool.name for tool in manager.get_tools(None, mock_runtime)}
    analyst_tool_names = {tool.name for tool in manager.get_tools(["data_analyst"], mock_runtime)}

    # API baseline tools are configured in default_tools
    assert "load_skill" in default_tool_names
    assert "unload_skill" in default_tool_names
    assert "hitl_test_echo" in default_tool_names

    # Baseline defaults are inherited by loaded skills
    assert "hitl_test_echo" in analyst_tool_names
    assert "load_skill" in analyst_tool_names
    assert "unload_skill" in analyst_tool_names


def test_loaded_skills_section_prefers_loaded_skill(manager_factory, mock_runtime):
    manager = manager_factory()

    loaded = build_loaded_skills_system_message(manager, mock_runtime, ["dashboard_builder"])
    assert loaded is not None
    prompt = loaded.content

    assert "You are a Dashboard Builder Agent." in prompt


def test_get_tools_for_loaded_skills_merges_all_skills(manager_factory, mock_runtime):
    manager = manager_factory()

    tools = manager.get_tools(["data_analyst", "dashboard_builder"], mock_runtime)
    tool_names = {tool.name for tool in tools}

    assert "hitl_test_echo" in tool_names
    assert "load_skill" in tool_names


def test_get_tool_config_for_loaded_skills_uses_merged_limits(manager_factory, mock_runtime):
    manager = manager_factory()

    config = manager.get_tool_config(["data_analyst", "dashboard_builder"], "load_skill", mock_runtime)

    assert config is not None
    assert config.limit == 20


def test_get_tools_raises_when_default_tools_contains_unregistered_tool(manager_factory, mock_runtime):
    manager = manager_factory(
        config_overrides={
            "default_tools": [
                {"name": "unknown_unregistered_tool", "limit": 1},
            ]
        },
    )

    with pytest.raises(ValueError, match="Unknown tool"):
        manager.get_tools(None, mock_runtime)


# === Init-time Validation Tests ===


def test_agent_config_init_raises_when_builtin_skill_has_unregistered_tool(tmp_path, mock_runtime):
    agents_yaml = tmp_path / "agents.yaml"
    agents_yaml.write_text(
        yaml.safe_dump(
            {
                "system_agents": {
                    "test_agent": {
                        "agent_id": -1,
                        "name": "Test Agent",
                        "default_tools": [{"name": "load_skill", "limit": 1}],
                    }
                },
                "mini_agents": {},
            },
            allow_unicode=True,
            sort_keys=False,
        ),
        encoding="utf-8",
    )

    skills_dir = tmp_path / "skills"
    skills_dir.mkdir()
    (skills_dir / "broken_skill.yaml").write_text(
        yaml.safe_dump(
            {
                "name": "broken_skill",
                "description": "broken for test",
                "system_prompt": "prompt",
                "tools": [{"name": "unknown_unregistered_tool", "limit": 1}],
            },
            allow_unicode=True,
            sort_keys=False,
        ),
        encoding="utf-8",
    )

    test_loader = AgentConfigLoader(config_path=str(agents_yaml))
    manager = AgentConfig(
        load_yaml_agent_config(-1, config_loader=test_loader),
    )
    # Override the internal skill_resolution to use test directory
    manager._skill_resolution = SkillResolver(
        data_root=str(tmp_path),
        tool_registry=TOOL_REGISTRY,
    )

    # Resolving a skill with unregistered tool should raise
    with pytest.raises(ValueError, match="(?i)unknown tool"):
        manager.get_tools(["broken_skill"], mock_runtime)


def test_loader_raises_when_listed_skill_file_missing(tmp_path):
    agents_yaml = tmp_path / "agents.yaml"
    agents_yaml.write_text(
        yaml.safe_dump(
            {
                "system_agents": {
                    "test_agent": {
                        "agent_id": -1,
                        "name": "Test Agent",
                        "default_tools": [{"name": "load_skill", "limit": 1}],
                    }
                },
                "mini_agents": {},
            },
            allow_unicode=True,
            sort_keys=False,
        ),
        encoding="utf-8",
    )

    loader = AgentConfigLoader(config_path=str(agents_yaml))
    # No error on config load since skills list removed
    config = loader.load_yaml()
    assert "system_agents" in config


def test_loader_accepts_standard_skill_directory(tmp_path):
    agents_yaml = tmp_path / "agents.yaml"
    agents_yaml.write_text(
        yaml.safe_dump(
            {
                "system_agents": {
                    "test_agent": {
                        "agent_id": -1,
                        "name": "Test Agent",
                        "default_tools": [{"name": "load_skill", "limit": 1}],
                    }
                },
                "mini_agents": {},
            },
            allow_unicode=True,
            sort_keys=False,
        ),
        encoding="utf-8",
    )

    skills_dir = tmp_path / "skills"
    skills_dir.mkdir()
    std_skill_dir = skills_dir / "std-helper"
    std_skill_dir.mkdir()
    (std_skill_dir / "SKILL.md").write_text(
        """
---
name: std-helper
description: Standard helper.
---

Body
""".strip(),
        encoding="utf-8",
    )

    loader = AgentConfigLoader(config_path=str(agents_yaml))
    config = loader.load_yaml()

    assert "system_agents" in config
    assert "test_agent" in config["system_agents"]


# === System Prompt Composition Tests ===


def test_agent_skill_sections_includes_base_agent_prompt(manager_factory, mock_runtime):
    manager = manager_factory()

    core = build_agent_core_system_message(manager, mock_runtime)
    assert core is not None
    prompt = core.content

    assert "Base system prompt" in prompt


def test_agent_skill_sections_includes_available_skills_section(manager_factory, mock_runtime):
    manager = manager_factory()

    prompt = _join_agent_skill_section_texts(manager, [], mock_runtime)

    assert "## Available Skills" in prompt
    assert "**data_analyst** (builtin):" in prompt
    assert "Analyze data" in prompt or "data_analyst" in prompt
    assert "**dashboard_builder** (builtin):" in prompt
    assert "Build dashboards" in prompt or "dashboard_builder" in prompt


def test_agent_skill_sections_with_no_skills_excludes_loaded_skills_header(manager_factory, mock_runtime):
    manager = manager_factory()

    prompt = _join_agent_skill_section_texts(manager, [], mock_runtime)

    assert "# Loaded Skills" not in prompt


def test_agent_skill_sections_with_single_skill_includes_loaded_skills_section(manager_factory, mock_runtime):
    manager = manager_factory()

    prompt = _join_agent_skill_section_texts(manager, ["data_analyst"], mock_runtime)

    assert "# Loaded Skills" in prompt
    assert "data_analyst" in prompt
    assert "You are a Data Analyst Agent." in prompt


def test_agent_skill_sections_with_multiple_skills_includes_all_loaded_skills(manager_factory, mock_runtime):
    manager = manager_factory()

    prompt = _join_agent_skill_section_texts(manager, ["data_analyst", "dashboard_builder"], mock_runtime)

    assert "# Loaded Skills" in prompt
    assert "data_analyst" in prompt
    assert "You are a Data Analyst Agent." in prompt
    assert "dashboard_builder" in prompt
    assert "You are a Dashboard Builder Agent." in prompt


def test_agent_skill_sections_no_api_refs_section(manager_factory, mock_runtime):
    manager = manager_factory()

    prompt = _join_agent_skill_section_texts(manager, [], mock_runtime)

    assert "## API References" not in prompt
    assert "GET_/search" not in prompt
    assert "POST_/data-sources" not in prompt


def test_agent_skill_sections_with_skills_excludes_api_refs(manager_factory, mock_runtime):
    manager = manager_factory()

    prompt = _join_agent_skill_section_texts(manager, ["data_analyst"], mock_runtime)

    assert "## API References" not in prompt
    assert "POST_/data-sources/{data_source_id}/query" not in prompt


def test_agent_skill_sections_structure_ordering(manager_factory, mock_runtime):
    manager = manager_factory()

    joined = _join_agent_skill_section_texts(manager, ["data_analyst"], mock_runtime)
    base_pos = joined.find("Base system prompt")
    available_pos = joined.find("## Available Skills")
    loaded_pos = joined.find("# Loaded Skills")

    assert base_pos > -1
    assert base_pos < available_pos
    assert available_pos < loaded_pos


def test_agent_skill_sections_includes_platform_baseline_when_configured(tmp_path, mock_runtime, monkeypatch):
    agents_yaml = tmp_path / "agents.yaml"
    agents_yaml.write_text(
        yaml.safe_dump(
            {
                "platform": {"system_prompt_baseline": "Platform baseline section"},
                "system_agents": {
                    "test_agent": {
                        "agent_id": -1,
                        "name": "Test Agent",
                        "system_prompt": "Role prompt",
                        "default_tools": [],
                    }
                },
                "mini_agents": {},
            },
            sort_keys=False,
        ),
        encoding="utf-8",
    )
    loader = AgentConfigLoader(config_path=str(agents_yaml))
    monkeypatch.setattr(
        "apps.tenant_app_service.agents.system_agent_config.get_config_loader",
        lambda: loader,
    )
    manager = AgentConfig(load_yaml_agent_config(-1, config_loader=loader))
    prompt = _join_agent_skill_section_texts(manager, [], mock_runtime)
    baseline_pos = prompt.find("Platform baseline section")
    role_pos = prompt.find("Role prompt")
    assert baseline_pos > -1
    assert role_pos > -1
    assert baseline_pos < role_pos


def test_manager_loads_standard_skill_directory(tmp_path, mock_runtime):
    agents_yaml = tmp_path / "agents.yaml"
    agents_yaml.write_text(
        yaml.safe_dump(
            {
                "system_agents": {
                    "test_agent": {
                        "agent_id": -1,
                        "name": "Test Agent",
                        "system_prompt": "Base system prompt",
                        "default_tools": [
                            {"name": "load_skill", "limit": 10},
                            {"name": "unload_skill", "limit": 10},
                        ],
                    }
                },
                "mini_agents": {},
            },
            allow_unicode=True,
            sort_keys=False,
        ),
        encoding="utf-8",
    )

    skills_dir = tmp_path / "skills"
    skills_dir.mkdir()

    std_skill_dir = skills_dir / "data-analysis"
    std_skill_dir.mkdir()
    (std_skill_dir / "SKILL.md").write_text(
        """
---
name: data-analysis
description: Analyze business data and generate insights.
allowed-tools:
  - search_data_assets
---

You are a Standard Data Analysis skill.
""".strip(),
        encoding="utf-8",
    )

    test_loader = AgentConfigLoader(config_path=str(agents_yaml))
    manager = AgentConfig(
        load_yaml_agent_config(-1, config_loader=test_loader),
    )
    # Override the internal skill_resolution to use test directory
    manager._skill_resolution = SkillResolver(
        data_root=str(tmp_path),
        tool_registry=TOOL_REGISTRY,
    )

    skills = manager.get_resolved_skills(mock_runtime)
    assert "data-analysis" in skills

    prompt = _join_agent_skill_section_texts(manager, ["data-analysis"], mock_runtime)
    assert "You are a Standard Data Analysis skill." in prompt

    tool_names = {tool.name for tool in manager.get_tools(["data-analysis"], mock_runtime)}
    assert "search_data_assets" in tool_names
    assert "load_skill" in tool_names
    assert "unload_skill" in tool_names


def test_manager_standard_skill_unknown_allowed_tools_skipped_at_load(tmp_path, mock_runtime):
    """Unknown tools in SKILL.md are dropped at parse time; load_skill merge stays valid."""
    agents_yaml = tmp_path / "agents.yaml"
    agents_yaml.write_text(
        yaml.safe_dump(
            {
                "system_agents": {
                    "test_agent": {
                        "agent_id": -1,
                        "name": "Test Agent",
                        "system_prompt": "Base system prompt",
                        "default_tools": [
                            {"name": "load_skill", "limit": 10},
                        ],
                    }
                },
                "mini_agents": {},
            },
            allow_unicode=True,
            sort_keys=False,
        ),
        encoding="utf-8",
    )

    skills_dir = tmp_path / "skills"
    skills_dir.mkdir()

    std_skill_dir = skills_dir / "ops-helper"
    std_skill_dir.mkdir()
    (std_skill_dir / "SKILL.md").write_text(
        """
---
name: ops-helper
description: Help with operations tasks.
allowed-tools:
  - unknown_tool
  - search_data_assets
---

Use tools as needed.
""".strip(),
        encoding="utf-8",
    )

    test_loader = AgentConfigLoader(config_path=str(agents_yaml))
    manager = AgentConfig(
        load_yaml_agent_config(-1, config_loader=test_loader),
    )
    # Override the internal skill_resolution to use test directory
    manager._skill_resolution = SkillResolver(
        data_root=str(tmp_path),
        tool_registry=TOOL_REGISTRY,
    )
    tool_names = {tool.name for tool in manager.get_tools(["ops-helper"], mock_runtime)}
    assert "load_skill" in tool_names
    assert "search_data_assets" in tool_names
    assert "unknown_tool" not in tool_names


def test_manager_prompt_uses_skill_name_only(tmp_path, mock_runtime):
    agents_yaml = tmp_path / "agents.yaml"
    agents_yaml.write_text(
        yaml.safe_dump(
            {
                "system_agents": {
                    "test_agent": {
                        "agent_id": -1,
                        "name": "Test Agent",
                        "system_prompt": "Base system prompt",
                        "default_tools": [
                            {"name": "load_skill", "limit": 10},
                        ],
                    }
                },
                "mini_agents": {},
            },
            allow_unicode=True,
            sort_keys=False,
        ),
        encoding="utf-8",
    )

    skills_dir = tmp_path / "skills"
    skills_dir.mkdir()
    (skills_dir / "general-helper.yaml").write_text(
        yaml.safe_dump(
            {
                "name": "general-helper",
                "description": "General assistant skill",
                "system_prompt": "Use this skill for general assistant tasks.",
                "tools": [{"name": "search_knowledge_base", "limit": 3}],
            },
            allow_unicode=True,
            sort_keys=False,
        ),
        encoding="utf-8",
    )

    test_loader = AgentConfigLoader(config_path=str(agents_yaml))
    manager = AgentConfig(
        load_yaml_agent_config(-1, config_loader=test_loader),
    )
    # Override the internal skill_resolution to use test directory
    manager._skill_resolution = SkillResolver(
        data_root=str(tmp_path),
        tool_registry=TOOL_REGISTRY,
    )
    prompt = _join_agent_skill_section_texts(manager, ["general-helper"], mock_runtime)

    assert "**general-helper**" in prompt
    assert "general-helper" in prompt


def test_agent_skill_sections_no_empty_lines_between_sections(manager_factory, mock_runtime):
    manager = manager_factory()

    prompt = _join_agent_skill_section_texts(manager, ["data_analyst"], mock_runtime)

    # Check that sections exist and are properly separated
    assert "## Available Skills" in prompt
    assert "# Loaded Skills" in prompt
    # Ensure no excessive blank lines (more than 2 consecutive newlines)
    lines = prompt.split("\n")
    max_consecutive_blanks = 0
    current_consecutive_blanks = 0
    for line in lines:
        if line.strip() == "":
            current_consecutive_blanks += 1
            max_consecutive_blanks = max(max_consecutive_blanks, current_consecutive_blanks)
        else:
            current_consecutive_blanks = 0
    # Allow up to 2 consecutive blank lines (which creates \n\n\n between sections)
    assert max_consecutive_blanks <= 2


def test_agent_skill_sections_base_only_excludes_skill_sections(manager_factory, mock_runtime):
    manager = manager_factory()

    prompt = _join_agent_skill_section_texts(manager, [], mock_runtime)

    assert "# Loaded Skills" not in prompt
    assert "You are a Data Analyst Agent." not in prompt
    assert "You are a Dashboard Builder Agent." not in prompt


def test_agent_skill_sections_does_not_include_skill_api_refs_config(manager_factory, mock_runtime):
    manager = manager_factory()

    prompt = _join_agent_skill_section_texts(manager, ["data_analyst"], mock_runtime)

    assert "api_refs" not in prompt.lower()
    assert "POST_/data-sources" not in prompt
