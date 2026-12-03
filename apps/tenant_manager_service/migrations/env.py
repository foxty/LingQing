"""Tenant manager Alembic environment configuration."""

import asyncio
from logging.config import fileConfig

from alembic import context
from sqlalchemy import pool
from sqlalchemy.engine import Connection
from sqlalchemy.ext.asyncio import async_engine_from_config

from apps.shared.infra.db.pg_distributed_lock import pg_distributed_lock_sync
from apps.shared.infra.db.url import sqlalchemy_url_for_alembic_ini
from apps.tenant_manager_service.db.models import Base
from apps.tenant_manager_service.db.session import (
    build_tenant_manager_db_url,
    build_tenant_manager_psycopg_conninfo,
)

TENANT_MANAGER_ALEMBIC_ADVISORY_LOCK = (0x4C514C47, 0x00004D41)

config = context.config

if config.config_file_name is not None:
    fileConfig(config.config_file_name)

config.set_main_option("sqlalchemy.url", sqlalchemy_url_for_alembic_ini(build_tenant_manager_db_url()))

target_metadata = Base.metadata


VERSION_TABLE = "tenant_manager_alembic_version"


def run_migrations_offline() -> None:
    """Run migrations in offline mode."""
    url = config.get_main_option("sqlalchemy.url")
    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        version_table=VERSION_TABLE,
    )

    with context.begin_transaction():
        context.run_migrations()


def do_run_migrations(connection: Connection) -> None:
    """Run migrations with a live connection."""
    context.configure(
        connection=connection,
        target_metadata=target_metadata,
        version_table=VERSION_TABLE,
    )

    with context.begin_transaction():
        context.run_migrations()


async def run_async_migrations() -> None:
    """Run migrations in async mode."""
    connectable = async_engine_from_config(
        config.get_section(config.config_ini_section, {}),
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )

    async with connectable.connect() as connection:
        await connection.run_sync(do_run_migrations)

    await connectable.dispose()


def run_migrations_online() -> None:
    """Run migrations in online mode under a Postgres advisory lock."""
    with pg_distributed_lock_sync(
        build_tenant_manager_psycopg_conninfo(),
        TENANT_MANAGER_ALEMBIC_ADVISORY_LOCK,
    ):
        asyncio.run(run_async_migrations())


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
