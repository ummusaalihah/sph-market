import asyncio
from unittest.mock import AsyncMock

import pytest
from httpx import ASGITransport, AsyncClient
from pydantic import ValidationError
from sqlalchemy.ext.asyncio import async_sessionmaker

from app import lifespan, main, worker
from app.core.config import Settings
from app.main import create_app
from app.modules.identity.dependencies import current_user
from app.modules.identity.models import Permission, Role, User


def config(**values):
    return Settings(
        _env_file=None,
        fx_provider="disabled",
        payment_provider="mock",
        notification_provider="mock",
        **values,
    )


@pytest.mark.parametrize(
    "name,limit",
    [
        ("idle_interval", 3600),
        ("active_interval", 3600),
        ("error_interval", 3600),
        ("shutdown_timeout", 300),
    ],
)
def test_worker_settings(name, limit, monkeypatch):
    monkeypatch.delenv("RUN_EMBEDDED_WORKER", raising=False)
    assert not config().run_embedded_worker
    for value in (0, -1, limit + 1):
        with pytest.raises(ValidationError):
            config(**{f"worker_{name}_seconds": value})


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "enabled,environment",
    [(False, "development"), (True, "testing"), (True, "development")],
)
async def test_disabled_or_test_execution(enabled, environment, monkeypatch):
    if environment == "testing":
        monkeypatch.delenv("PYTEST_CURRENT_TEST")
    engine = AsyncMock()
    app = create_app(config(run_embedded_worker=enabled, app_env=environment), engine)
    async with app.router.lifespan_context(app):
        assert app.state.worker_task is None
        assert not app.state.worker_health.enabled
    engine.dispose.assert_not_awaited()


@pytest.mark.asyncio
async def test_responsive_lifespan_graceful_stop_and_private_health(monkeypatch):
    monkeypatch.delenv("PYTEST_CURRENT_TEST")
    started = asyncio.Event()
    finish = asyncio.Event()
    events = []
    engine = AsyncMock()
    factory = async_sessionmaker()

    async def job(session):
        started.set()
        await finish.wait()
        events.append("completed")
        return 1

    async def dispose():
        events.append("disposed")

    engine.dispose.side_effect = dispose
    next_job = AsyncMock(return_value=0)
    monkeypatch.setattr(main, "create_engine", lambda _: engine)
    monkeypatch.setattr(main, "create_session_factory", lambda _: factory)
    monkeypatch.setattr(
        lifespan, "operations", lambda *_: {"first": job, "second": next_job}
    )
    app = create_app(config(run_embedded_worker=True))
    async with asyncio.timeout(3), app.router.lifespan_context(app):
        await started.wait()
        assert app.state.session_factory is factory
        async with AsyncClient(
            transport=ASGITransport(app=app), base_url="http://test"
        ) as client:
            assert (await client.get("/health/live")).json() == {"status": "ok"}
            assert (await client.get("/health/worker")).status_code == 401
            role = Role(name="worker", permissions=[Permission(code="audit_logs.read")])
            app.dependency_overrides[current_user] = lambda: User(role=role)
            assert (await client.get("/health/worker")).status_code == 403
            role.name = "owner"
            response = await client.get("/health/worker")
            assert response.json()["enabled"] and response.json()["running"]
        asyncio.get_running_loop().call_soon(finish.set)
    next_job.assert_not_awaited()
    assert events == ["completed", "disposed"]
    assert app.state.worker_task.done() and not app.state.worker_health.running


@pytest.mark.asyncio
async def test_timeout_cancels_inflight_work_before_return():
    started = asyncio.Event()
    cleaned = asyncio.Event()

    async def stuck(session):
        started.set()
        try:
            await asyncio.Event().wait()
        finally:
            cleaned.set()

    runner = worker.Worker(
        async_sessionmaker(),
        config(worker_shutdown_timeout_seconds=1),
        {"stuck": stuck},
        "embedded",
    )
    task = runner.start()
    await asyncio.wait_for(started.wait(), 2)
    await asyncio.wait_for(runner.shutdown(task), 3)
    assert task.cancelled() and cleaned.is_set()
    assert runner.health.last_error is None


@pytest.mark.asyncio
async def test_unexpected_exit_is_degraded_and_sanitized(monkeypatch, caplog):
    monkeypatch.delenv("PYTEST_CURRENT_TEST")
    monkeypatch.setattr(
        worker.Worker, "run_worker", AsyncMock(side_effect=RuntimeError("sensitive"))
    )
    engine = AsyncMock()
    app = create_app(config(run_embedded_worker=True), engine)
    app.state.session_factory = async_sessionmaker()
    async with app.router.lifespan_context(app):
        await asyncio.wait({app.state.worker_task}, timeout=2)
        assert not app.state.worker_health.running
        assert app.state.worker_health.last_error == "RuntimeError"
        assert (
            "terminated unexpectedly" in caplog.text and "sensitive" not in caplog.text
        )
    engine.dispose.assert_not_awaited()


@pytest.mark.asyncio
async def test_standalone_ignores_embedding_flag(monkeypatch):
    engine = AsyncMock()
    monkeypatch.setattr(worker, "settings", config(run_embedded_worker=False))
    monkeypatch.setattr(worker, "create_engine", lambda _: engine)
    monkeypatch.setattr(
        worker, "create_session_factory", lambda _: async_sessionmaker()
    )

    async def once(self):
        assert self.mode == "standalone"
        self.stop.set()

    monkeypatch.setattr(worker.Worker, "run_worker", once)
    await asyncio.wait_for(worker.main(), 2)
    engine.dispose.assert_awaited_once()


@pytest.mark.asyncio
async def test_backoff_is_per_operation_and_recovers(monkeypatch):
    clock = 100
    monkeypatch.setattr(worker, "monotonic", lambda: clock)
    failed = AsyncMock(side_effect=[OSError(), OSError(), 1])
    healthy = AsyncMock(return_value=1)
    runner = worker.Worker(
        async_sessionmaker(),
        config(worker_error_interval_seconds=10),
        {"receipts": failed, "batches": healthy},
        "embedded",
    )
    for clock in (100, 101, 110, 129):
        assert await runner.run_worker_iteration() == 1
    assert failed.await_count == 2 and healthy.await_count == 4
    assert runner.health.consecutive_failures == 2
    assert runner.health.last_successful is None
    clock = 130
    assert await runner.run_worker_iteration() == 2
    assert runner.health.last_successful == runner.health.last_completed
    assert runner.health.consecutive_failures == 0
