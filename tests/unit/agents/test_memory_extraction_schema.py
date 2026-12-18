"""Memory extractor response contract tests."""

import pytest
from pydantic import ValidationError

from apps.shared.common.domain.memory import MemoryEvidenceScope, MemoryKind
from apps.tenant_app_service.agents.context.derive.extraction_dtos import MemoryExtractionResult
from apps.tenant_app_service.agents.system_agent_config import AgentConfigLoader


def test_thread_extraction_has_content_ignores_blank_fields():
    empty = MemoryExtractionResult.model_validate({"thread": {"narrative": "  ", "goals": [" "]}})
    assert empty.thread.has_content() is False
    filled = MemoryExtractionResult.model_validate(
        {"thread": {"constraints": [{"kind": "guardrail", "content": "Use samples", "confidence": 0.8}]}}
    )
    assert filled.thread.has_content() is True


def test_registered_rollup_memory_extractor_schema():
    loader = AgentConfigLoader()
    rollup_config = loader.create_mini_agent_config(agent_name="RollupMemoryExtractor")
    assert rollup_config.system_prompt
    assert rollup_config.response_format is MemoryExtractionResult
    assert rollup_config.max_tokens == 8192

    kinds = [kind.value for kind in MemoryKind]
    rollup = rollup_config.response_format.model_validate(
        {
            "thread": {
                "narrative": "Status",
                "working_patterns": [{"kind": kind, "content": "Example", "confidence": 0.8} for kind in kinds],
            },
            "user_memory_changes": [],
        }
    )
    assert all(
        item.kind is kind for item, kind in zip(rollup.thread.working_patterns, MemoryKind, strict=True)
    )
    definitions = MemoryExtractionResult.model_json_schema()["$defs"]
    assert "structured" not in definitions["AddMemoryExtraction"]["properties"]
    assert "structured" not in definitions["SupersedeMemoryExtraction"]["properties"]


@pytest.mark.parametrize(
    "proposal",
    [
        {"action": "add", "kind": "fact", "content": "Example", "target_id": 357},
        {"action": "add", "kind": "fact", "content": "Example", "evidence_scope": "unspecified"},
        {"action": "supersede", "kind": "preference", "content": "Example"},
        {"action": "supersede", "target_id": "357", "kind": "preference", "content": "Example"},
        {"action": "invalidate", "target_id": 0},
        {"action": "invalidate", "target_id": -1},
        {"action": "invalidate", "target_id": True},
        {"action": "invalidate", "target_id": "357"},
        {"action": "invalidate", "target_id": 357, "content": "Example"},
        {"action": "invalidate", "target_id": 357, "evidence_turn": 0},
        {"action": "invalidate", "target_id": 357, "confidence": 1.1},
        {"action": "delete", "target_id": 357},
    ],
)
def test_extractor_omits_only_the_malformed_change(proposal):
    evidence = {
        "evidence_turn": 1,
        "evidence_scope": "explicit_durable",
        "confidence": 1.0,
    }
    valid = {**evidence, "action": "add", "kind": "preference", "content": "Use metric units"}
    result = MemoryExtractionResult.model_validate(
        {"thread": {"goals": ["Review sample"]}, "user_memory_changes": [{**evidence, **proposal}, valid]}
    )
    assert result.thread.goals == ["Review sample"]
    assert [change.action for change in result.user_memory_changes] == ["add"]
    assert result.user_memory_changes[0].kind is MemoryKind.PREFERENCE
    assert result.user_memory_changes[0].evidence_scope is MemoryEvidenceScope.EXPLICIT_DURABLE


def test_bad_change_list_does_not_discard_thread():
    result = MemoryExtractionResult.model_validate({"thread": {"goals": ["Review"]}, "user_memory_changes": {}})
    assert result.thread.goals == ["Review"]
    assert result.user_memory_changes == []


@pytest.mark.parametrize(("kind", "confidence"), [("unknown", 0.8), ("fact", 1.1)])
def test_extractor_schema_rejects_invalid_playbook_assertions(kind, confidence):
    with pytest.raises(ValidationError):
        MemoryExtractionResult.model_validate(
            {
                "thread": {
                    "narrative": "Status",
                    "constraints": [{"kind": kind, "content": "Example", "confidence": confidence}],
                },
                "user_memory_changes": [],
            }
        )