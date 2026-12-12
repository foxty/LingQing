"""Render thread operational playbook as LLM markdown (Layer A)."""

from __future__ import annotations

from apps.tenant_app_service.agents.token_counter import count_tokens
from apps.tenant_app_service.chat.domain.thread.playbook import ThreadOperationalPlaybook


def format_thread_playbook_for_prompt(playbook: ThreadOperationalPlaybook, *, max_tokens: int) -> str:
    """Fit whole entries, including their headings, into the estimated token budget."""
    sections = (
        ("Goals", playbook.goals),
        ("Constraints", [item.content for item in playbook.constraints]),
        ("Avoid", [item.content for item in playbook.anti_patterns]),
        ("What works", [item.content for item in playbook.working_patterns]),
        ("Open / blocked", playbook.open_items),
        ("Verified", playbook.verified),
        ("Artifacts", playbook.artifact_refs),
    )
    text = ""
    for heading, items in sections:
        section_header = f"\n\n## {heading}"
        for item in items:
            if not item.strip():
                continue
            candidate = f"{text or '# Thread playbook'}{section_header}\n- {item}"
            if count_tokens([], system_prompt=candidate) <= max_tokens:
                text = candidate
                section_header = ""
    return text


def render_prompt_markdown_from_storage(raw: object, *, max_tokens: int) -> str | None:
    """Parse persisted JSON and return LLM markdown, or None if invalid."""
    playbook = ThreadOperationalPlaybook.from_storage(raw)
    if playbook is None:
        return None
    return format_thread_playbook_for_prompt(playbook, max_tokens=max_tokens)
