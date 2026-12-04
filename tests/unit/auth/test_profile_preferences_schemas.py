"""Profile preference DTO validation and merge."""

import pytest
from pydantic import ValidationError as PydanticValidationError

from apps.tenant_app_service.auth.schemas import (
    AGENT_CONTEXT_BIO_MAX_CHARS,
    AgentContextPreferencesDTO,
    UpdateProfilePreferencesRequest,
)
from apps.tenant_app_service.auth.service import _merge_preferences_dict


def test_agent_context_strips_and_nulls_empty_bio():
    dto = AgentContextPreferencesDTO(bio="  hello  ", agent_instructions="")
    assert dto.bio == "hello"
    assert dto.agent_instructions is None


def test_agent_context_rejects_overlong_bio():
    with pytest.raises(PydanticValidationError):
        AgentContextPreferencesDTO(bio="x" * (AGENT_CONTEXT_BIO_MAX_CHARS + 1))


def test_merge_clears_bio_when_null():
    merged = _merge_preferences_dict(
        {"agent_context": {"bio": "old", "agent_instructions": "keep"}},
        {"agent_context": {"bio": None}},
    )
    assert "bio" not in merged.get("agent_context", {})
    assert merged["agent_context"]["agent_instructions"] == "keep"


def test_update_profile_request_validates_timezone():
    UpdateProfilePreferencesRequest(timezone_iana="Asia/Shanghai")