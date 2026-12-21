"""Sequential database-backed work for FastAPI and python -m app.worker."""

import asyncio
import logging
import signal
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from functools import partial
from time import monotonic

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

import app.db.models  # noqa: F401 - register all mappings in standalone mode
from app.core.config import Settings, settings
from app.core.logging import configure_logging, unexpected_context
from app.db.session import create_engine, create_session_factory
from app.modules.notifications.provider import (
    NotificationProvider,
    select_notification_provider,
)
from app.modules.notifications.worker import process_notification_work
from app.modules.orders.receipt import generate_next
from app.modules.orders.service import clean_expired_rate_limits, release_expired_unpaid
from app.modules.payments.provider import PaymentProvider, select_payment_provider
from app.modules.payments.worker import process_webhook_work, reconcile_pending_payment
from app.modules.pricing.fx import configured_provider, scheduled_refresh
from app.modules.procurement.worker import close_expired_batch
from app.modules.refunds.worker import process_refund_work
from app.modules.rollovers.worker import expire_rollover_proposals
from app.modules.whatsapp.retention import retention_job
from app.modules.whatsapp.worker import process as process_whatsapp

logger = logging.getLogger(__name__)
Operation = Callable[[AsyncSession], Awaitable[int]]


@dataclass
class WorkerHealth:
    enabled: bool
    running: bool = False
    last_completed: datetime | None = None
    last_successful: datetime | None = None
    last_error: str | None = None
    consecutive_failures: int = 0


def operations(
    config: Settings, payment: PaymentProvider, notification: NotificationProvider
) -> dict[str, Operation]:
    return {
        "webhooks": partial(process_webhook_work, provider=payment),
        "payments": partial(reconcile_pending_payment, provider=payment),
        "refunds": partial(process_refund_work, provider=payment),
        "rollovers": expire_rollover_proposals,
        "receipts": partial(generate_next, config=config),
        "notifications": partial(
            process_notification_work,
            provider=notification,
            templates=config.whatsapp_templates,
            config=config,
            amount_templates=config.whatsapp_amount_templates,
        ),
        "fx": partial(scheduled_refresh, provider=configured_provider(config)),
        "batches": close_expired_batch,
        "reservations": release_expired_unpaid,
        "rate_limits": clean_expired_rate_limits,
        **(
            {"whatsapp_retention": retention_job(config)}
            if config.whatsapp_retention_enabled
            else {}
        ),
        **(
            {"whatsapp": partial(process_whatsapp, config=config)}
            if config.whatsapp_simulator_enabled or config.whatsapp_bot_enabled
            else {}
        ),
    }


@dataclass
class Worker:
    factory: async_sessionmaker[AsyncSession]
    config: Settings
    jobs: dict[str, Operation]
    mode: str
    health: WorkerHealth = field(default_factory=lambda: WorkerHealth(enabled=True))
    stop: asyncio.Event = field(default_factory=asyncio.Event)
    failures: dict[str, int] = field(default_factory=dict)
    retry_at: dict[str, float] = field(default_factory=dict)

    async def run_worker_iteration(self) -> int:
        processed = 0
        failed = False
        for name, operation in self.jobs.items():
            if self.stop.is_set():
                return processed
            started = monotonic()
            if self.retry_at.get(name, 0) > started:
                continue
            context = {"mode": self.mode, "operation": name}
            try:
                # Session close rolls back any unfinished transaction, including
                # on cancellation. Services own all durable commits.
                async with self.factory() as session:
                    count = await operation(session)
                    error = session.info.pop("worker_error", None)
            except Exception as exc:  # noqa: BLE001 - isolate independent jobs
                error = unexpected_context(None, exc)
            context["duration_ms"] = round((monotonic() - started) * 1000)
            if error:
                failed = True
                attempts = self.failures.get(name, 0) + 1
                self.failures[name] = attempts
                delay = min(
                    3600,
                    self.config.worker_error_interval_seconds
                    * 2 ** min(attempts - 1, 12),
                )
                self.retry_at[name] = monotonic() + delay
                self.health.last_error = error["exception_class"]
                logger.error(
                    "Worker operation failed",
                    extra={**context, **error, "consecutive_failures": attempts},
                )
                continue
            self.failures.pop(name, None)
            self.retry_at.pop(name, None)
            processed += count
            if count:
                logger.info(
                    "Worker operation completed", extra={**context, "processed": count}
                )
        self.health.last_completed = datetime.now(UTC)
        if failed:
            self.health.consecutive_failures += 1
        elif not self.failures:
            self.health.last_successful = self.health.last_completed
            self.health.consecutive_failures = 0
        return processed

    async def run_worker(self) -> None:
        while not self.stop.is_set():
            count = await self.run_worker_iteration()
            delay = (
                self.config.worker_active_interval_seconds
                if count
                else self.config.worker_idle_interval_seconds
            )
            if self.retry_at:
                delay = min(delay, max(1, min(self.retry_at.values()) - monotonic()))
            try:
                await asyncio.wait_for(self.stop.wait(), delay)
            except TimeoutError:
                pass

    def start(self) -> asyncio.Task[None]:
        task = asyncio.create_task(self.run_worker(), name="sph-worker")
        self.health.running = True
        task.add_done_callback(self._terminated)
        logger.info("Worker started", extra={"mode": self.mode, "enabled": True})
        return task

    def _terminated(self, task: asyncio.Task[None]) -> None:
        self.health.running = False
        exc = None if task.cancelled() else task.exception()
        if self.stop.is_set() and exc is None:
            return
        error = (
            unexpected_context(None, exc)
            if exc
            else {
                "exception_class": "CancelledError"
                if task.cancelled()
                else "UnexpectedExit"
            }
        )
        self.health.last_error = error["exception_class"]
        self.health.consecutive_failures += 1
        logger.error(
            "Worker terminated unexpectedly",
            extra={
                "mode": self.mode,
                **error,
                "consecutive_failures": self.health.consecutive_failures,
            },
        )

    async def shutdown(self, task: asyncio.Task[None]) -> None:
        self.stop.set()
        try:
            await asyncio.wait(
                {task}, timeout=self.config.worker_shutdown_timeout_seconds
            )
        finally:
            if not task.done():
                logger.warning("Worker shutdown timed out", extra={"mode": self.mode})
                task.cancel()
            await asyncio.gather(task, return_exceptions=True)
            logger.info("Worker stopped", extra={"mode": self.mode})


async def main() -> None:
    configure_logging()
    jobs = operations(
        settings,
        select_payment_provider(settings),
        select_notification_provider(settings),
    )
    engine = create_engine(settings)
    try:
        worker = Worker(create_session_factory(engine), settings, jobs, "standalone")
        loop = asyncio.get_running_loop()
        for sig in (signal.SIGTERM, signal.SIGINT):
            loop.add_signal_handler(sig, worker.stop.set)
        task = worker.start()
        task.add_done_callback(lambda _: worker.stop.set())
        try:
            await worker.stop.wait()
        finally:
            await worker.shutdown(task)
            for sig in (signal.SIGTERM, signal.SIGINT):
                loop.remove_signal_handler(sig)
        if not task.cancelled():
            task.result()
    finally:
        await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
