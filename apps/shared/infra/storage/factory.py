"""Process-wide ``ObjectStore`` factory."""

from __future__ import annotations

from apps import config as app_config
from apps.shared.infra.logging import get_logger
from apps.shared.infra.storage.local_object_store import LocalObjectStore
from apps.shared.infra.storage.object_store import ObjectStore
from apps.shared.infra.storage.s3_object_store import S3ObjectStore

logger = get_logger(__name__)

_object_store_instance: ObjectStore | None = None


def reset_object_store_cache() -> None:
    """Clear cached object store (for tests)."""
    global _object_store_instance
    _object_store_instance = None


def get_object_store() -> ObjectStore:
    """Return a process-wide ObjectStore (default: local under DATA_ROOT)."""
    global _object_store_instance

    env = app_config.EnvConfig
    storage_type = str(env.FILE_STORAGE_TYPE or "local").lower()
    if storage_type not in {"local", "s3"}:
        raise ValueError(f"Unsupported FILE_STORAGE_TYPE for ObjectStore: {storage_type!r}")

    if _object_store_instance is not None:
        return _object_store_instance

    if not env.DATA_ROOT_PATH:
        raise ValueError("DATA_ROOT_PATH must be set for ObjectStore")

    if storage_type == "s3":
        if not env.S3_BUCKET:
            raise ValueError("S3_BUCKET is required when FILE_STORAGE_TYPE=s3")
        logger.debug(
            "Using S3ObjectStore bucket=%s data_root=%s",
            env.S3_BUCKET,
            env.DATA_ROOT_PATH,
        )
        _object_store_instance = S3ObjectStore(
            bucket=env.S3_BUCKET,
            data_root=env.DATA_ROOT_PATH,
            region=env.S3_REGION,
            prefix=env.S3_PREFIX,
            endpoint_url=env.S3_ENDPOINT_URL or None,
            access_key_id=env.OBJECT_STORAGE_ACCESS_KEY or None,
            secret_access_key=env.OBJECT_STORAGE_SECRET_KEY or None,
            use_ssl=env.S3_USE_SSL,
        )
        return _object_store_instance

    logger.debug("Using LocalObjectStore data_root=%s", env.DATA_ROOT_PATH)
    _object_store_instance = LocalObjectStore(data_root=env.DATA_ROOT_PATH)
    return _object_store_instance