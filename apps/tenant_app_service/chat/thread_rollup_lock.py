"""Per-thread serialization for cumulative thread memory rollups.

In-process ``asyncio`` locks coalesce tasks within one API worker.
``pg_distributed_lock`` (``pg_advisory_session_lock`` on a dedicated psycopg connection)
serializes across workers; rollup DML stays on the SQLAlchemy/asyncpg session.

Rollup keys are namespaced separately from turn admission
(``thread_advisory_lock_keys``) so a long rollup does not block new turns.
"""

from __future__ import annotations

import asyncio
import zlib
from collections import defaultdict
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from sqlalchemy.ext.asyncio import AsyncSession

from apps.shared.infra.db.pg_distributed_lock import pg_distributed_lock
from apps.shared.infra.db.session import build_tenant_app_psycopg_conninfo

# Turn admission uses key1 = tenant_id. Rollup uses a fixed namespace in key1.
_ROLLUP_ADVISORY_KEY1_NAMESPACE = 0x52554F4C  # "RUOL"

_rollup_async_locks: defaultdict[str, asyncio.Lock] = defaultdict(asyncio.Lock)


def thread_rollup_advisory_lock_keys(tenant_id: int, thread_id: str) -> tuple[int, int]:
    """Stable two-key advisory lock identity for thread memory rollup (tenant, thread)."""
    thread_hash = zlib.crc32(thread_id.encode("utf-8")) & 0x7FFFFFFF
    key1 = _ROLLUP_ADVISORY_KEY1_NAMESPACE ^ (tenant_id & 0x7FFFFFFF)
    return key1, thread_hash


@asynccontextmanager
async def thread_memory_rollup_lock(thread_id: str) -> AsyncIterator[None]:
    """Coalesce concurrent rollup tasks within one process (optional fast path)."""
    async with _rollup_async_locks[thread_id]:
        yield


@asynccontextmanager
async def guard_thread_memory_rollup(
    _db: AsyncSession,
    *,
    tenant_id: int,
    thread_id: str,
) -> AsyncIterator[None]:
    """In-process queue, then cluster-wide ``pg_distributed_lock``, then rollup work.

    Rollup reads/writes use ``db`` (SQLAlchemy/asyncpg pool). The advisory lock is held on a
    dedicated psycopg connection via ``pg_advisory_session_lock`` — same pattern as LangGraph
    checkpointer setup — so the lock is not tied to the pooled asyncpg driver.
    """
    async with thread_memory_rollup_lock(thread_id):
        lock_key = thread_rollup_advisory_lock_keys(tenant_id, thread_id)
        async with pg_distributed_lock(build_tenant_app_psycopg_conninfo(), lock_key):
            yield
