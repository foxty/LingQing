"""Live app workspace filesystem helpers (SDK bootstrap on disk)."""

from __future__ import annotations

import shutil
from pathlib import Path

from apps.shared.infra.logging import get_logger

logger = get_logger(__name__)

_SHARED_ROOT = Path(__file__).resolve().parents[1]
_PY_API_SDK_SOURCE = _SHARED_ROOT / "sdk" / "py-api"


def bootstrap_python_sdk(app_path: Path) -> None:
    """Copy Python SDK into ``<app_path>/lingqing_sdk`` when missing."""
    if not _PY_API_SDK_SOURCE.exists():
        logger.warning("Python SDK source not found at %s, skipping SDK bootstrap", _PY_API_SDK_SOURCE)
        return

    sdk_dest = app_path / "lingqing_sdk"
    if sdk_dest.exists():
        logger.debug("Python SDK already exists at %s, skipping copy", sdk_dest)
        return

    shutil.copytree(_PY_API_SDK_SOURCE, sdk_dest)
    logger.info("Copied Python SDK to %s", sdk_dest)
