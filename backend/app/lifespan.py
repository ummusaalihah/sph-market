import logging
import os
from collections.abc import Callable
from contextlib import asynccontextmanager
from typing import Protocol

from fastapi import FastAPI
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from app.core.config import Settings
from app.modules.notifications.provider import select_notification_provider
from app.modules.payments.provider import select_payment_provider
from app.worker import Worker, WorkerHealth, operations

logger = logging.getLogger(__name__)


class DisposableEngine(Protocol):
    async def dispose(self) -> None: ...


def make_lifespan(
    engine_factory: Callable[[Settings], AsyncEngine],
    session_factory: Callable[[AsyncEngine], async_sessionmaker[AsyncSession]],
):
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        app.state.payment_provider = select_payment_provider(app.state.settings)
        app.state.notification_provider = select_notification_provider(
            app.state.settings
        )
        config = app.state.settings
        injected = app.state.injected_engine
        app.state.db_engine = (
            injected if injected is not None else engine_factory(config)
        )
        enabled = (
            config.run_embedded_worker
            and config.app_env != "testing"
            and "PYTEST_CURRENT_TEST" not in os.environ
        )
        app.state.worker_health = WorkerHealth(enabled=enabled)
        app.state.worker_task = None
        try:
            if injected is None or (
                enabled and getattr(app.state, "session_factory", None) is None
            ):
                app.state.session_factory = session_factory(app.state.db_engine)
            if enabled:
                worker = Worker(
                    app.state.session_factory,
                    config,
                    operations(
                        config,
                        app.state.payment_provider,
                        app.state.notification_provider,
                    ),
                    "embedded",
                    app.state.worker_health,
                )
                app.state.worker_task = worker.start()
            else:
                logger.info(
                    "Worker disabled", extra={"mode": "embedded", "enabled": False}
                )
            try:
                yield
            finally:
                if app.state.worker_task is not None:
                    await worker.shutdown(app.state.worker_task)
        finally:
            if injected is None:
                await app.state.db_engine.dispose()
                app.state.db_engine = None
                app.state.session_factory = None

    return lifespan
