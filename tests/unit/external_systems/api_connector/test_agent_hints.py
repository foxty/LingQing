from apps.shared.external_systems.api_connector.agent_hints import (
    api_search_result_hints,
    call_external_api_client_error_hint,
)


def test_api_search_result_hints_with_agent_instructions():
    hints = api_search_result_hints(has_agent_instructions=True)
    assert len(hints) == 2
    assert "connector" in hints[0].lower()
    assert "operation schema" in hints[1].lower()
    assert "get_api_" not in hints[0]


def test_api_search_result_hints_without_agent_instructions():
    hints = api_search_result_hints(has_agent_instructions=False)
    assert len(hints) == 1
    assert "operation schema" in hints[0].lower()


def test_call_external_api_client_error_hint_4xx():
    hint = call_external_api_client_error_hint(status_code=422)
    assert hint is not None
    assert "HTTP 422" in hint
    assert "operation schema" in hint.lower()


def test_call_external_api_client_error_hint_not_client():
    assert call_external_api_client_error_hint(status_code=500) is None
    assert call_external_api_client_error_hint(status_code=None) is None