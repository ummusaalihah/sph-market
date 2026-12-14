from collections.abc import Callable
from contextlib import asynccontextmanager
from typing import Protocol

from fastapi import FastAPI
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from app.core.config import Settings
from app.modules.notifications.provider import select_notification_provider
from app.modules.payments.provider import select_payment_provider


class DisposableEngine(Protocol):
    async def dispose(self) -> None: ...


def make_lifespan(
    engine_factory: Callable[[Settings], AsyncEngine],
    session_factory: Callable[[AsyncEngine], async_sessionmaker[AsyncSession]],
):
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        app.state.payment_provider = select_payment_provider(app.state.settings)
        app.state.notification_provider = select_notification_provider(app.state.settings)
        if app.state.db_engine is None:
            app.state.db_engine = engine_factory(app.state.settings)
        if app.state.injected_engine is None:
            app.state.session_factory = session_factory(app.state.db_engine)
        try:
            yield
        finally:
            await app.state.db_engine.dispose()
            app.state.db_engine = None
            app.state.session_factory = None

    return lifespan
