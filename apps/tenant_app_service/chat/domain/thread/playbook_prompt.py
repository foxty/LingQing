"""Render thread operational playbook as LLM markdown (Layer A)."""

from __future__ import annotations

from apps.shared.common.token_estimate import estimate_text_tokens
from apps.tenant_app_service.chat.domain.thread.playbook import ThreadOperationalPlaybook, clip_text

_THREAD_MEMORY_TITLE = "# Thread memory"


def format_thread_playbook_for_prompt(playbook: ThreadOperationalPlaybook, *, max_tokens: int) -> str:
    """Fit narrative and whole list entries, including headings, into the estimated token budget."""
    compact = playbook.compact()
    text = ""
    if compact.narrative.strip():
        narrative = compact.narrative.strip()
        while narrative:
            candidate = f"{_THREAD_MEMORY_TITLE}\n\n{narrative}"
            if estimate_text_tokens(candidate) <= max_tokens:
                text = candidate
                break
            narrative = clip_text(narrative, max(40, len(narrative) - 80))

    sections = (
        ("Goals", compact.goals),
        ("Constraints", [item.content for item in compact.constraints]),
        ("Avoid", [item.content for item in compact.anti_patterns]),
        ("What works", [item.content for item in compact.working_patterns]),
        ("Open / blocked", compact.open_items),
        ("Verified", compact.verified),
        ("Artifacts", compact.artifact_refs),
    )
    for heading, items in sections:
        section_header = f"\n\n## {heading}"
        for item in items:
            if not item.strip():
                continue
            candidate = f"{text or _THREAD_MEMORY_TITLE}{section_header}\n- {item}"
            if estimate_text_tokens(candidate) <= max_tokens:
                text = candidate
                section_header = ""
    return text


def render_prompt_markdown_from_storage(raw: object, *, max_tokens: int) -> str | None:
    """Parse persisted JSON and return LLM markdown, or None if invalid."""
    playbook = ThreadOperationalPlaybook.from_storage(raw)
    if playbook is None:
        return None
    rendered = format_thread_playbook_for_prompt(playbook, max_tokens=max_tokens)
    return rendered or None
