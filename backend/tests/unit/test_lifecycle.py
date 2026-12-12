from contextlib import asynccontextmanager

import pytest
from fastapi import Request

from app.core.config import Settings
from app.db.session import get_db
from app.main import create_app


def test_application_import_without_database_url():
    app = create_app(Settings(database_url="", _env_file=None))  # pyright: ignore[reportCallIssue]
    assert app.state.db_engine is None


@pytest.mark.asyncio
async def test_applications_own_and_dispose_resources(monkeypatch):
    from app import main

    engines = []

    class Engine:
        disposed = False

        async def dispose(self):
            self.disposed = True

    def create_engine(_config):
        result = Engine()
        engines.append(result)
        return result

    monkeypatch.setattr(main, "create_engine", create_engine)
    monkeypatch.setattr(main, "create_session_factory", lambda engine: object())
    config = Settings(database_url="postgresql+asyncpg://example@localhost/test", _env_file=None)  # pyright: ignore[reportCallIssue]
    first, second = create_app(config), create_app(config)
    async with first.router.lifespan_context(first), second.router.lifespan_context(second):
        assert first.state.db_engine is not second.state.db_engine
        assert first.state.session_factory is not second.state.session_factory
    assert len(engines) == 2
    assert all(engine.disposed for engine in engines)


@pytest.mark.asyncio
async def test_get_db_uses_request_application_session_factory():
    session = object()

    @asynccontextmanager
    async def factory():
        yield session

    app = create_app(Settings(database_url="", _env_file=None))  # pyright: ignore[reportCallIssue]
    app.state.session_factory = factory
    request = Request({"type": "http", "app": app})
    generator = get_db(request)
    assert await anext(generator) is session
    await generator.aclose()


@pytest.mark.asyncio
async def test_api_fixture_blocks_database_access(client, test_app):
    from fastapi import Depends

    async def database_route(session=Depends(get_db)):  # noqa: B008 - FastAPI dependency declaration
        return {"ok": True}

    test_app.add_api_route("/test/database-guard", database_route)
    response = await client.get("/test/database-guard")
    assert response.status_code == 500
    assert response.json()["error"]["code"] == "INTERNAL_SERVER_ERROR"


def test_production_debug_is_disabled():
    config = Settings(app_env="production", debug=True, database_url="", _env_file=None)  # pyright: ignore[reportCallIssue]
    assert create_app(config).debug is False
