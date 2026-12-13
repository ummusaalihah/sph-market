import asyncio
from collections.abc import Callable
from contextlib import asynccontextmanager, suppress
from typing import Protocol

from fastapi import FastAPI
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from app.core.config import Settings
from app.modules.orders.housekeeping import run_housekeeping


class DisposableEngine(Protocol):
    async def dispose(self) -> None: ...


def make_lifespan(
    engine_factory: Callable[[Settings], AsyncEngine],
    session_factory: Callable[[AsyncEngine], async_sessionmaker[AsyncSession]],
):
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        housekeeping_task = None
        if app.state.db_engine is None:
            app.state.db_engine = engine_factory(app.state.settings)
        if app.state.injected_engine is None:
            app.state.session_factory = session_factory(app.state.db_engine)
            housekeeping_task = asyncio.create_task(
                run_housekeeping(app.state.session_factory)
            )
        try:
            yield
        finally:
            if housekeeping_task is not None:
                housekeeping_task.cancel()
                with suppress(asyncio.CancelledError):
                    await housekeeping_task
            await app.state.db_engine.dispose()
            app.state.db_engine = None
            app.state.session_factory = None

    return lifespan
