"""Memory extractor response contract tests."""

import pytest
from pydantic import ValidationError

from apps.tenant_app_service.agents.context.derive.extraction_dtos import MemoryExtractionResult
from apps.tenant_app_service.agents.system_agent_config import AgentConfigLoader
from apps.tenant_app_service.chat.domain.thread.playbook import PlaybookAssertionKind


def test_registered_extractor_schema_keeps_playbook_kinds_and_optional_candidates():
    config = AgentConfigLoader().create_mini_agent_config(agent_name="MemoryExtractor")
    assert config.system_prompt
    schema = config.response_format
    assert schema is MemoryExtractionResult

    kinds = [kind.value for kind in PlaybookAssertionKind]
    result = schema.model_validate(
        {"thread": {"working_patterns": [{"kind": kind, "content": "Example", "confidence": 0.8} for kind in kinds]}}
    )

    assert [item.kind for item in result.thread.working_patterns] == kinds
    assert result.user_candidates == []


@pytest.mark.parametrize(("kind", "confidence"), [("unknown", 0.8), ("fact", 1.1)])
def test_extractor_schema_rejects_invalid_playbook_assertions(kind, confidence):
    with pytest.raises(ValidationError):
        MemoryExtractionResult.model_validate(
            {"thread": {"constraints": [{"kind": kind, "content": "Example", "confidence": confidence}]}}
        )
