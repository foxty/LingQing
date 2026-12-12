"""Allowed remote hosts for skill package URL validation and fetch."""

from __future__ import annotations

SKILL_SOURCE_EXACT_HOSTS: frozenset[str] = frozenset(
    {
        "skills.sh",
        "www.skills.sh",
        "github.com",
        "www.github.com",
        "codeload.github.com",
    }
)
SKILL_SOURCE_SUFFIX_HOSTS: frozenset[str] = frozenset(
    {
        ".githubusercontent.com",
    }
)


def _host_matches_suffix_rules(host: str, *, exact: frozenset[str], suffixes: frozenset[str]) -> bool:
    normalized = host.lower().rstrip(".")
    if normalized in exact:
        return True
    for suffix in suffixes:
        rule = suffix if suffix.startswith(".") else f".{suffix}"
        if normalized.endswith(rule) or normalized == rule.lstrip("."):
            return True
    return False


def is_allowed_skill_source_host(host: str | None) -> bool:
    if not host:
        return False
    return _host_matches_suffix_rules(
        host,
        exact=SKILL_SOURCE_EXACT_HOSTS,
        suffixes=SKILL_SOURCE_SUFFIX_HOSTS,
    )
