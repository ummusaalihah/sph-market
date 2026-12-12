from collections.abc import AsyncIterator

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from pydantic import BaseModel
from sqlalchemy import make_url, text
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.pool import NullPool

from app.core.config import Settings, settings
from app.core.exceptions import (
    ConflictError,
    PermissionDeniedError,
    ResourceNotFoundError,
)
from app.db.session import get_db
from app.main import create_app

EXPECTED_TEST_DATABASE = "smh_market_test"
EXPECTED_TEST_USER = "smh_market_test_user"
TRANSACTION_TEST_TABLE = "_test_transaction_records"


class NoopEngine:
    async def dispose(self) -> None:
        return None


class RequiredPayload(BaseModel):
    value: int


@pytest_asyncio.fixture
async def test_app():
    app = create_app(
        Settings(  # pyright: ignore[reportCallIssue]
            database_url="", test_database_url="", _env_file=None
        ),
        database_engine=NoopEngine(),
    )

    async def forbidden_db():
        raise AssertionError("API test attempted database access")

    app.dependency_overrides[get_db] = forbidden_db

    @app.get("/test/not-found")
    async def not_found():
        raise ResourceNotFoundError()

    @app.get("/test/conflict")
    async def conflict():
        raise ConflictError()

    @app.get("/test/denied")
    async def denied():
        raise PermissionDeniedError()

    @app.get("/test/unexpected")
    async def unexpected():
        raise RuntimeError("secret internal detail")

    @app.post("/test/validation")
    async def validation(payload: RequiredPayload):
        return payload

    return app


@pytest_asyncio.fixture
async def client(test_app):
    async with (
        test_app.router.lifespan_context(test_app),
        AsyncClient(
            transport=ASGITransport(app=test_app, raise_app_exceptions=False),
            base_url="http://testserver",
        ) as async_client,
    ):
        yield async_client


def get_test_database_url(config: Settings = settings) -> str:
    """Return a validated test-only database URL.

    This intentionally never falls back to ``database_url``. The exact
    database and role checks prevent an incorrectly configured test run from
    writing to the development database.
    """
    database_url = config.test_database_url
    if not database_url:
        raise RuntimeError(
            "TEST_DATABASE_URL is required for database tests; "
            "DATABASE_URL will not be used as a fallback."
        )

    url = make_url(database_url)
    if url.database != EXPECTED_TEST_DATABASE:
        raise RuntimeError(
            "TEST_DATABASE_URL must point to the smh_market_test database."
        )
    if url.username != EXPECTED_TEST_USER:
        raise RuntimeError("TEST_DATABASE_URL must use the smh_market_test_user role.")

    return database_url


@pytest.fixture(scope="function")
def test_database_url() -> str:
    return get_test_database_url()


@pytest_asyncio.fixture(scope="function")
async def db_engine(test_database_url: str) -> AsyncIterator[AsyncEngine]:
    engine = create_async_engine(
        test_database_url,
        pool_pre_ping=True,
        poolclass=NullPool,
        connect_args={
            "server_settings": {
                "lock_timeout": "5000",
                "statement_timeout": "10000",
            }
        },
    )
    try:
        async with engine.connect() as connection:
            result = await connection.execute(
                text("SELECT current_database(), current_user")
            )
            database, user = result.one()
            if database != EXPECTED_TEST_DATABASE or user != EXPECTED_TEST_USER:
                raise RuntimeError(
                    "Connected PostgreSQL identity does not match the expected test database."
                )
        yield engine
    finally:
        await engine.dispose()


@pytest_asyncio.fixture(scope="function")
async def db_session_factory(
    db_engine: AsyncEngine,
) -> AsyncIterator[async_sessionmaker[AsyncSession]]:
    yield async_sessionmaker(
        bind=db_engine,
        class_=AsyncSession,
        expire_on_commit=False,
        autoflush=False,
    )


@pytest_asyncio.fixture(scope="function")
async def db_session(
    db_engine: AsyncEngine,
) -> AsyncIterator[AsyncSession]:
    async with db_engine.connect() as connection:
        transaction = await connection.begin()
        session = AsyncSession(
            bind=connection,
            join_transaction_mode="create_savepoint",
            expire_on_commit=False,
            autoflush=False,
        )
        try:
            yield session
        finally:
            await session.close()
            if transaction.is_active:
                await transaction.rollback()


@pytest_asyncio.fixture(scope="function")
async def transaction_test_table(
    db_engine: AsyncEngine,
) -> AsyncIterator[str]:
    """Create and remove the dedicated table used by transaction tests."""
    async with db_engine.begin() as connection:
        await connection.execute(text(f"DROP TABLE IF EXISTS {TRANSACTION_TEST_TABLE}"))
        await connection.execute(
            text(
                f"CREATE TABLE {TRANSACTION_TEST_TABLE} "
                "(id integer PRIMARY KEY, value text NOT NULL)"
            )
        )

    try:
        yield TRANSACTION_TEST_TABLE
    finally:
        async with db_engine.begin() as connection:
            await connection.execute(
                text(f"DROP TABLE IF EXISTS {TRANSACTION_TEST_TABLE}")
            )
