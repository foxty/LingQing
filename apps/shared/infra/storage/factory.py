"""Process-wide ``ObjectStore`` factory."""

from __future__ import annotations

from apps.config import EnvConfig
from apps.shared.infra.logging import get_logger
from apps.shared.infra.storage.local_object_store import LocalObjectStore
from apps.shared.infra.storage.object_store import ObjectStore

logger = get_logger(__name__)

_object_store_instance: ObjectStore | None = None


def reset_object_store_cache() -> None:
    """Clear cached object store (for tests)."""
    global _object_store_instance
    _object_store_instance = None


def get_object_store() -> ObjectStore:
    """Return a process-wide ObjectStore (default: local under DATA_ROOT)."""
    global _object_store_instance

    storage_type = str(EnvConfig.FILE_STORAGE_TYPE or "local").lower()
    if storage_type == "s3":
        raise ValueError(
            "ObjectStore S3 adapter is not implemented yet (PR 4). "
            "Charts and keyed storage require FILE_STORAGE_TYPE=local until then; "
            "document FileStorage can still use s3 independently."
        )

    if storage_type != "local":
        raise ValueError(f"Unsupported FILE_STORAGE_TYPE for ObjectStore: {storage_type!r}")

    if _object_store_instance is not None:
        return _object_store_instance

    if not EnvConfig.DATA_ROOT_PATH:
        raise ValueError("DATA_ROOT_PATH must be set for local ObjectStore")

    logger.debug("Using LocalObjectStore data_root=%s", EnvConfig.DATA_ROOT_PATH)
    _object_store_instance = LocalObjectStore(data_root=EnvConfig.DATA_ROOT_PATH)
    return _object_store_instance