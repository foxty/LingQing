"""Live app environment names (dev / test / prod).

Imported by sandbox controller, scheduled tasks, and live_app workspace code.
Keeps env validation out of ``live_app`` capability imports and off ``data_paths`` (path helpers only).
"""

from __future__ import annotations

ALLOWED_LIVE_APP_ENVIRONMENTS = frozenset({"dev", "test", "prod"})
DEFAULT_LIVE_APP_ENVIRONMENT = "prod"


def normalize_live_app_environment(environment: str) -> str:
    """Validate and normalize a live app environment name."""
    normalized = (environment or "").strip().lower()
    if normalized not in ALLOWED_LIVE_APP_ENVIRONMENTS:
        raise ValueError(f"Invalid environment '{environment}'. Allowed: {sorted(ALLOWED_LIVE_APP_ENVIRONMENTS)}")
    return normalized
