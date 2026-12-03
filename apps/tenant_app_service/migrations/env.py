"""Alembic environment configuration."""

import asyncio
from logging.config import fileConfig

from alembic import context
from sqlalchemy import pool
from sqlalchemy.engine import Connection
from sqlalchemy.ext.asyncio import async_engine_from_config

# Import models and session config
from apps.shared.infra.db.models import Base
from apps.shared.infra.db.pg_distributed_lock import pg_distributed_lock_sync
from apps.shared.infra.db.session import build_main_db_url, build_tenant_app_psycopg_conninfo
from apps.shared.infra.db.url import sqlalchemy_url_for_alembic_ini

# Cross-container single-flight (must not collide with other advisory lock users).
TENANT_APP_ALEMBIC_ADVISORY_LOCK = (0x4C514C47, 0x0000414C)

# this is the Alembic Config object, which provides
# access to the values within the .ini file in use.
config = context.config

# Interpret the config file for Python logging.
# This line sets up loggers basically.
if config.config_file_name is not None:
    fileConfig(config.config_file_name)

# Set database URL from our dynamic configuration
# This supports both SQLite and PostgreSQL based on EnvConfig.DB_TYPE
config.set_main_option("sqlalchemy.url", sqlalchemy_url_for_alembic_ini(build_main_db_url()))

# add your model's MetaData object here
# for 'autogenerate' support
target_metadata = Base.metadata

# other values from the config, defined by the needs of env.py,
# can be acquired:
# my_important_option = config.get_main_option("my_important_option")
# ... etc.


def run_migrations_offline() -> None:
    """Run migrations in 'offline' mode.

    This configures the context with just a URL
    and not an Engine, though an Engine is acceptable
    here as well.  By skipping the Engine creation
    we don't even need a DBAPI to be available.

    Calls to context.execute() here emit the given string to the
    script output.
    """
    url = config.get_main_option("sqlalchemy.url")
    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )

    with context.begin_transaction():
        context.run_migrations()


def do_run_migrations(connection: Connection) -> None:
    """Run migrations with the given connection."""
    context.configure(connection=connection, target_metadata=target_metadata)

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
    """Run migrations in 'online' mode under a Postgres advisory lock."""
    with pg_distributed_lock_sync(
        build_tenant_app_psycopg_conninfo(),
        TENANT_APP_ALEMBIC_ADVISORY_LOCK,
    ):
        asyncio.run(run_async_migrations())


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
