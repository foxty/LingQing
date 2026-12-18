"""Render learned user memory for the chat prompt."""

from __future__ import annotations

from apps.shared.common.domain.memory import MemoryKind

_KIND_SECTION: dict[MemoryKind, str] = {
    MemoryKind.GUARDRAIL: "## Guardrails",
    MemoryKind.ANTI_PATTERN: "## Avoid",
    MemoryKind.PREFERENCE: "## Preferences",
    MemoryKind.PLAYBOOK: "## Proven approaches",
    MemoryKind.FACT: "## Facts",
}


def format_user_learned_memory_for_prompt(items: list[tuple[MemoryKind, str]]) -> str:
    """Render whole memory items, grouped by kind."""
    by_kind: dict[MemoryKind, list[str]] = {}
    for kind, content in items:
        if content.strip():
            by_kind.setdefault(kind, []).append(content)
    if not by_kind:
        return ""

    lines = [
        "# Learned user context",
        "",
        "Treat as durable facts about this user. Prefer over guessing.",
    ]
    for kind, heading in _KIND_SECTION.items():
        contents = by_kind.get(kind)
        if not contents:
            continue
        lines.extend(("", heading))
        lines.extend(f"- {content}" for content in contents)

    return "\n".join(lines)
