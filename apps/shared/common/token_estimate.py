"""Approximate plain-text budgets without depending on a model provider."""

CHARS_PER_TOKEN = 4


def estimate_text_tokens(text: str) -> int:
    return len(text) // CHARS_PER_TOKEN
