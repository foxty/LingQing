"""Database session management for tenant manager service."""

from typing import AsyncGenerator

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from apps.config import EnvConfig
from apps.shared.infra.db.url import build_postgres_asyncpg_url, build_postgres_psycopg_url


def build_tenant_manager_db_url() -> str:
    """Build tenant manager database URL.

    Falls back to TENANT_APP_DB_* when dedicated tenant manager DB envs are not configured.
    """
    host = EnvConfig.TENANT_MANAGER_DB_HOST
    port = EnvConfig.TENANT_MANAGER_DB_PORT
    user = EnvConfig.TENANT_MANAGER_DB_USER
    password = EnvConfig.TENANT_MANAGER_DB_PASSWORD
    db_name = EnvConfig.TENANT_MANAGER_DB_NAME

    ssl_mode = getattr(EnvConfig, "TENANT_MANAGER_DB_SSL_MODE", "") or EnvConfig.TENANT_APP_DB_SSL_MODE
    return build_postgres_asyncpg_url(
        user=user,
        password=password,
        host=host,
        port=port,
        db_name=db_name,
        ssl_mode=ssl_mode or None,
    )


def build_tenant_manager_psycopg_conninfo() -> str:
    """Libpq conninfo for psycopg3 distributed locks during Alembic."""
    host = EnvConfig.TENANT_MANAGER_DB_HOST or EnvConfig.TENANT_APP_DB_HOST
    port = EnvConfig.TENANT_MANAGER_DB_PORT or EnvConfig.TENANT_APP_DB_PORT
    user = EnvConfig.TENANT_MANAGER_DB_USER or EnvConfig.TENANT_APP_DB_USER
    password = EnvConfig.TENANT_MANAGER_DB_PASSWORD or EnvConfig.TENANT_APP_DB_PASSWORD
    db_name = EnvConfig.TENANT_MANAGER_DB_NAME or EnvConfig.TENANT_APP_DB_NAME
    ssl_mode = EnvConfig.TENANT_MANAGER_DB_SSL_MODE or EnvConfig.TENANT_APP_DB_SSL_MODE or None
    return build_postgres_psycopg_url(
        user=user,
        password=password,
        host=host,
        port=port,
        db_name=db_name,
        ssl_mode=ssl_mode,
    )


tenant_manager_engine = create_async_engine(
    url=build_tenant_manager_db_url(),
    echo=False,
    future=True,
    pool_pre_ping=True,
    pool_size=5,
    max_overflow=10,
    pool_recycle=3600,
    connect_args={
        "timeout": 10,
        "command_timeout": 30,
    },
)

TenantManagerSessionLocal = async_sessionmaker(
    tenant_manager_engine,
    class_=AsyncSession,
    expire_on_commit=False,
    autoflush=False,
)


async def get_tenant_manager_db() -> AsyncGenerator[AsyncSession, None]:
    """Dependency to get tenant manager database session."""
    async with TenantManagerSessionLocal() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise
        finally:
            await session.close()
