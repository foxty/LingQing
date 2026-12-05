"""Short, pattern-based hints for API connector discovery and invocation (no tool call signatures)."""

from __future__ import annotations

_HINT_CONNECTOR_GUIDANCE = (
    "This connector has provider-specific guidance not included in search results; "
    "load connector detail once per connector before the first API call on that connector."
)
_HINT_OPERATION_SCHEMA = (
    "Confirm path, query, header, and body parameters from the operation schema "
    "for this hit before invoking the API."
)
_HINT_CLIENT_ERROR_RETRY = (
    "Client error: verify the operation schema and parameter shapes before retrying; "
    "connector-level guidance may list required filters, auth quirks, or field formats."
)


def api_search_result_hints(*, has_agent_instructions: bool) -> list[str]:
    """Hints attached to search_apis hits (operation/connector ids are already in the payload)."""
    hints = [_HINT_OPERATION_SCHEMA]
    if has_agent_instructions:
        hints.insert(0, _HINT_CONNECTOR_GUIDANCE)
    return hints


def call_external_api_client_error_hint(*, status_code: int | None) -> str | None:
    """Hint appended on 4xx external API failures seen by the agent."""
    if status_code is None or status_code < 400 or status_code >= 500:
        return None
    return f"HTTP {status_code}. {_HINT_CLIENT_ERROR_RETRY}"