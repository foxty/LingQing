"""Agent YAML memory.runtime settings."""

from apps.tenant_app_service.agents.agent_config import AgentConfig


def test_prompt_memory_settings_from_agent_yaml():
    config = AgentConfig(
        {
            "agent_id": 1,
            "name": "Test",
            "memory": {
                "runtime": {
                    "tail_message_groups": 12,
                    "in_run_summary": {"soft_token_budget": 32000},
                }
            },
        }
    )
    assert config.prompt_run_tail_message_groups == 12
    assert config.in_run_summary_soft_token_budget == 32000


def test_prompt_memory_defaults():
    config = AgentConfig({"agent_id": 1, "name": "Test"})
    assert config.prompt_run_tail_message_groups == 50
    assert config.main_timeline_turn_limit == 4
    assert config.in_run_summary_soft_token_budget is None


def test_main_timeline_from_yaml():
    config = AgentConfig(
        {"agent_id": 1, "name": "Test", "memory": {"long_term": {"main_timeline_turns": 6}}}
    )
    assert config.main_timeline_turn_limit == 6