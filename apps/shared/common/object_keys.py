"""Shared grammar for object-key relative segments (not product namespaces)."""


def normalize_object_key_relative(relative: str) -> str:
    """Normalize a posix relative segment for storage keys (non-empty, no ``..``)."""
    cleaned = (relative or "").strip().replace("\\", "/").strip("/")
    if not cleaned:
        raise ValueError("object key relative segment must be non-empty")
    parts = [part for part in cleaned.split("/") if part and part != "."]
    if ".." in parts:
        raise ValueError("object key relative segment must not contain '..'")
    return "/".join(parts)
