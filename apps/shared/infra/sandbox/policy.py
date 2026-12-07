"""Sandbox execution policy shared by the controller and agent tools."""

from __future__ import annotations

SANDBOX_ALLOWED_WORKING_DIRS: frozenset[str] = frozenset({"/workspace", "/app_root"})
SANDBOX_DEFAULT_WORKING_DIR = "/workspace"

_SANDBOX_WORKDIR_HINT = (
    "Keep working_dir='/workspace' and run: cd <directory> && <command>. "
    "To shell against a live app workspace, pass with_context.app_context "
    "(app_id, environment); the tool mounts /app_root for you."
)


def sandbox_working_dir_error(working_dir: str) -> str | None:
    """Return a user-facing error message when ``working_dir`` is not allowed, else ``None``."""
    wd = (working_dir or SANDBOX_DEFAULT_WORKING_DIR).strip()
    if wd in SANDBOX_ALLOWED_WORKING_DIRS:
        return None
    return (
        f"working_dir must be {SANDBOX_DEFAULT_WORKING_DIR!r} or '/app_root' (only with app_context); got {wd!r}. "
        f"{_SANDBOX_WORKDIR_HINT}"
    )
