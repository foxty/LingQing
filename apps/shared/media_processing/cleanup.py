"""Scheduled, bounded janitor for expired or thread-deleted chat originals."""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime, timedelta

from apps.shared.infra.db.models import MediaAsset
from apps.shared.infra.db.session import app_db_session
from apps.shared.infra.logging import get_logger
from apps.shared.infra.storage.factory import get_object_store
from apps.shared.infra.storage.object_store import ObjectStore
from apps.shared.media_processing.repository import AssetIdentity, MediaAssetRepository
from apps.shared.media_processing.service import checked_storage_key

logger = get_logger(__name__)

_MAX_BATCH = 100
_DELETE_CONCURRENCY = 8
_DELETE_TIMEOUT_SECONDS = 10
_CLEANUP_LEASE = timedelta(minutes=5)


async def cleanup_media_assets(*, tenant_id: int, limit: int = 25, storage: ObjectStore | None = None) -> int:
    """Lease up to ``limit`` due rows for a tenant, then delete objects outside a DB session.

    The availability checks exclude expired/deleted assets before any worker can
    lease them. A competing pin and expiry claim use the same row lock; a pin
    committed first clears expiry and is no longer eligible. Failed or abandoned
    deletes retain their rows and are retried after the lease. Missing blobs are
    a success, including when a worker previously deleted one but didn't commit.
    """
    if limit < 1:
        return 0
    async with app_db_session() as db:
        now = datetime.now(UTC)
        retry_at = now + _CLEANUP_LEASE
        assets = await MediaAssetRepository(db).lock_due(tenant_id, now=now, limit=min(limit, _MAX_BATCH))
        for asset in assets:
            asset.cleanup_retry_at = retry_at

    if not assets:
        return 0
    storage = storage or get_object_store()
    slots = asyncio.Semaphore(_DELETE_CONCURRENCY)

    async def delete_original(asset: MediaAsset) -> AssetIdentity | None:
        try:
            async with slots, asyncio.timeout(_DELETE_TIMEOUT_SECONDS):
                await storage.delete(checked_storage_key(asset))
        except Exception as exc:
            logger.warning(
                "media_cleanup_object_failed",
                extra={"media_id": asset.id, "error_type": type(exc).__name__},
            )
            return None
        return asset.tenant_id, asset.thread_id, asset.id

    purged = [ident for ident in await asyncio.gather(*(delete_original(asset) for asset in assets)) if ident]
    if not purged:
        return 0
    async with app_db_session() as db:
        return await MediaAssetRepository(db).delete_claimed(purged, retry_at=retry_at)
