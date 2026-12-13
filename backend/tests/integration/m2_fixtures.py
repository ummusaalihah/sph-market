"""Isolated schema lifecycle for M2 integration tests."""

from contextlib import asynccontextmanager

import pytest_asyncio
from sqlalchemy import insert, text

import app.db.models  # noqa: F401
from app.db.base import Base
from app.modules.settings.models import BusinessSettings


@asynccontextmanager
async def isolated_m2_schema(db_engine):
    tables = list(Base.metadata.sorted_tables)
    created = []
    async with db_engine.begin() as connection:
        for table in tables:
            if (
                await connection.scalar(
                    text("SELECT to_regclass(:name)"), {"name": table.name}
                )
                is not None
            ):
                raise RuntimeError(
                    f"Refusing to modify existing test table: {table.name}"
                )
    try:
        async with db_engine.begin() as connection:
            for table in tables:
                await connection.run_sync(table.create, checkfirst=False)
                created.append(table)
            await connection.execute(
                insert(BusinessSettings).values(
                    id=1,
                    price_update_mode="approval",
                    default_markup_percentage=0,
                    exchange_rate_buffer_percentage=0,
                    rate_refresh_interval_minutes=60,
                    rate_max_age_minutes=120,
                    standard_refund_percentage=90,
                    preorder_deposit_percentage=50,
                    quote_validity_minutes=15,
                )
            )
        yield
    finally:
        if created:
            async with db_engine.begin() as connection:
                for table in reversed(created):
                    await connection.run_sync(table.drop, checkfirst=True)


@pytest_asyncio.fixture
async def m2_schema(db_engine):
    async with isolated_m2_schema(db_engine):
        yield


@pytest_asyncio.fixture
async def m2_session(m2_schema, db_session):
    yield db_session
