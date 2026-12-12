import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

pytestmark = pytest.mark.asyncio


async def test_connects_to_expected_test_database(db_session: AsyncSession) -> None:
    result = await db_session.execute(
        text("SELECT current_database(), current_user")
    )
    database, user = result.one()

    assert database == "smh_market_test"
    assert user == "smh_market_test_user"


async def test_database_sessions_are_independent(
    db_session_factory: async_sessionmaker[AsyncSession],
) -> None:
    async with db_session_factory() as first, db_session_factory() as second:
        first_connection = await first.connection()
        second_connection = await second.connection()

        assert first_connection is not second_connection


async def test_outer_transaction_rollback_removes_persisted_change(
    db_engine,
    transaction_test_table: str,
) -> None:
    async with db_engine.connect() as connection:
        outer_transaction = await connection.begin()
        session = AsyncSession(
            bind=connection,
            join_transaction_mode="create_savepoint",
            expire_on_commit=False,
        )
        try:
            await session.execute(
                text(
                    f"INSERT INTO {transaction_test_table} (id, value) "
                    "VALUES (1, 'rolled back')"
                )
            )
            await session.commit()
            await outer_transaction.rollback()
        finally:
            await session.close()

    async with db_engine.connect() as verification_connection:
        result = await verification_connection.execute(
            text(f"SELECT count(*) FROM {transaction_test_table}")
        )
        assert result.scalar_one() == 0


async def test_db_session_commit_stays_inside_outer_transaction(
    transaction_test_table: str,
    db_engine,
    db_session: AsyncSession,
) -> None:
    await db_session.execute(
        text(
            f"INSERT INTO {transaction_test_table} (id, value) "
            "VALUES (2, 'session commit')"
        )
    )
    await db_session.commit()

    async with db_engine.connect() as verification_connection:
        result = await verification_connection.execute(
            text(f"SELECT count(*) FROM {transaction_test_table}")
        )
        assert result.scalar_one() == 0
