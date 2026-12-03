"""LangGraph checkpoint schema setup under pg advisory lock (integration)."""

from __future__ import annotations

import os

import psycopg
import pytest
from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
from psycopg.rows import dict_row
from psycopg_pool import AsyncConnectionPool

from apps.shared.infra.db.url import build_postgres_psycopg_url
from apps.tenant_app_service.agents import graph_checkpointer

pytestmark = pytest.mark.integration


def _conn_string() -> str:
    return build_postgres_psycopg_url(
        user=os.environ["TENANT_APP_DB_USER"],
        password=os.environ["TENANT_APP_DB_PASSWORD"],
        host=os.environ["TENANT_APP_DB_HOST"],
        port=int(os.environ["TENANT_APP_DB_PORT"]),
        db_name=os.environ["TENANT_APP_DB_NAME"],
        ssl_mode=os.environ.get("TENANT_APP_DB_SSL_MODE") or None,
    )


async def _drop_checkpoint_tables(conn_string: str) -> None:
    async with await psycopg.AsyncConnection.connect(conn_string, autocommit=True) as conn:
        async with conn.cursor() as cur:
            await cur.execute(
                """
                DROP TABLE IF EXISTS checkpoint_writes, checkpoints,
                    checkpoint_blobs, checkpoint_migrations CASCADE
                """
            )


@pytest.mark.asyncio
async def test_checkpoint_schema_setup_idempotent(pg_container):
    """Setup is idempotent; advisory lock is exercised on each call.

    Cross-process contention (multiple Uvicorn workers) is enforced by
    ``pg_distributed_lock`` in production — not duplicated here: parallel
    ``setup()`` in one pytest process can hang (advisory lock + pool I/O).
    """
    conn_string = _conn_string()
    await _drop_checkpoint_tables(conn_string)

    pool = AsyncConnectionPool(
        conninfo=conn_string,
        min_size=1,
        max_size=3,
        kwargs={"autocommit": True, "prepare_threshold": 0, "row_factory": dict_row},
        check=AsyncConnectionPool.check_connection,
        reconnect_timeout=120.0,
    )
    await pool.open()
    try:
        saver = AsyncPostgresSaver(pool)
        await graph_checkpointer._setup_checkpoint_schema(pool, saver)
        await graph_checkpointer._setup_checkpoint_schema(pool, saver)
    finally:
        await pool.close()

    async with await psycopg.AsyncConnection.connect(
        conn_string,
        autocommit=True,
        row_factory=dict_row,
    ) as conn:
        async with conn.cursor() as cur:
            await cur.execute("SELECT COUNT(*) AS n FROM checkpoint_migrations")
            row = await cur.fetchone()
            assert row is not None and row["n"] >= 1