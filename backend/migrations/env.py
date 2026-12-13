import asyncio
from logging.config import fileConfig

from alembic import context
from sqlalchemy import pool, text
from sqlalchemy.engine import Connection
from sqlalchemy.ext.asyncio import create_async_engine

import app.db.models  # noqa: F401
from app.core.config import settings
from app.db.base import Base
from app.db.migration_config import (
    resolve_database_url,
    validate_test_database_identity,
)

config = context.config

if config.config_file_name is not None:
    fileConfig(config.config_file_name)

target_metadata = Base.metadata


def get_migration_mode() -> str:
    return context.get_x_argument(as_dictionary=True).get("mode", "normal")


def get_database_url(mode: str | None = None) -> str:
    return resolve_database_url(settings, mode or get_migration_mode())


def run_migrations_offline() -> None:
    mode = get_migration_mode()
    if mode == "test":
        raise RuntimeError(
            "Test migrations require online mode for database identity verification."
        )

    context.configure(
        url=get_database_url(mode),
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )

    with context.begin_transaction():
        context.run_migrations()


def do_run_migrations(connection: Connection) -> None:
    context.configure(
        connection=connection,
        target_metadata=target_metadata,
    )

    with context.begin_transaction():
        context.run_migrations()


async def run_async_migrations() -> None:
    mode = get_migration_mode()
    connectable = create_async_engine(
        get_database_url(mode),
        poolclass=pool.NullPool,
    )

    try:
        async with connectable.connect() as connection:
            if mode == "test":
                result = await connection.execute(
                    text("SELECT current_database(), current_user")
                )
                database, user = result.one()
                validate_test_database_identity(database, user)
                await connection.rollback()
            await connection.run_sync(do_run_migrations)
    finally:
        await connectable.dispose()


def run_migrations_online() -> None:
    asyncio.run(run_async_migrations())


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
