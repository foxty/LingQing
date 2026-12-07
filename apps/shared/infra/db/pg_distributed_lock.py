"""Postgres advisory locks for cross-process / cross-container single-flight."""

from __future__ import annotations

from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager, contextmanager
from typing import TYPE_CHECKING, TypeVar

import psycopg

if TYPE_CHECKING:
    from psycopg import AsyncConnection

T = TypeVar("T")


@asynccontextmanager
async def pg_advisory_session_lock(
    conn: AsyncConnection,
    key1: int,
    key2: int,
) -> AsyncIterator[AsyncConnection]:
    """Block on ``pg_advisory_lock`` for this connection; unlock on exit."""
    async with conn.cursor() as cur:
        await cur.execute("SELECT pg_advisory_lock(%s, %s)", (key1, key2))
    try:
        yield conn
    finally:
        async with conn.cursor() as cur:
            await cur.execute("SELECT pg_advisory_unlock(%s, %s)", (key1, key2))


@asynccontextmanager
async def pg_distributed_lock(
    conninfo: str,
    lock_key: tuple[int, int],
    *,
    connect_kwargs: dict | None = None,
) -> AsyncIterator[AsyncConnection]:
    """Dedicated DB connection held for the duration of a cluster-wide advisory lock.

    Use a connection *outside* any pool whose members are needed while the lock is held
    (e.g. LangGraph ``setup()`` uses the checkpointer pool).
    """
    kwargs = {"autocommit": True, **(connect_kwargs or {})}
    async with await psycopg.AsyncConnection.connect(conninfo, **kwargs) as conn:
        async with pg_advisory_session_lock(conn, lock_key[0], lock_key[1]):
            yield conn


async def run_under_pg_distributed_lock(
    conninfo: str,
    lock_key: tuple[int, int],
    fn: Callable[[], Awaitable[T]],
    *,
    connect_kwargs: dict | None = None,
) -> T:
    """Acquire lock on a dedicated connection, then run ``fn``."""
    async with pg_distributed_lock(conninfo, lock_key, connect_kwargs=connect_kwargs):
        return await fn()


@contextmanager
def pg_distributed_lock_sync(
    conninfo: str,
    lock_key: tuple[int, int],
    *,
    connect_kwargs: dict | None = None,
):
    """Blocking session lock for sync callers (e.g. Alembic ``env.py``)."""
    kwargs = {"autocommit": True, **(connect_kwargs or {})}
    with psycopg.connect(conninfo, **kwargs) as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT pg_advisory_lock(%s, %s)", lock_key)
        try:
            yield
        finally:
            with conn.cursor() as cur:
                cur.execute("SELECT pg_advisory_unlock(%s, %s)", lock_key)
