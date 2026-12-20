# SPH Market backend

Run commands from the backend directory. Use a local PostgreSQL database and the mock payment and notification providers for development. Copy settings from [.env.example](.env.example) into a private `.env`, set `DATABASE_URL` and `JWT_SECRET`, and set `FX_PROVIDER=disabled` for offline work. See [container setup](CONTAINER.md) for initial owner and role provisioning.

```sh
uv sync --frozen
uv run alembic upgrade head
RUN_EMBEDDED_WORKER=true uv run uvicorn app.main:app
```

For separate processes, run `RUN_EMBEDDED_WORKER=false uv run uvicorn app.main:app` and `uv run python -m app.worker` in separate terminals. The standalone command ignores the embedded flag and expects a migrated database. In the activated environment or Docker image use `python -m app.worker`. Local PDF generation requires DejaVu Sans.

## Worker settings

| Backend environment variable | Default | Meaning |
| --- | --- | --- |
| RUN_EMBEDDED_WORKER | false | Start a task in each API process. Testing mode and pytest suppress automatic startup. |
| WORKER_IDLE_INTERVAL_SECONDS | 10 | Delay after an empty pass, 1–3600 seconds |
| WORKER_ACTIVE_INTERVAL_SECONDS | 1 | Delay after processing work, 1–3600 seconds |
| WORKER_ERROR_INTERVAL_SECONDS | 10 | Initial delay for a failed operation, 1–3600 seconds |
| WORKER_SHUTDOWN_TIMEOUT_SECONDS | 15 | Grace period for the current operation, 1–300 seconds |

No schema migration is required for these settings. Keep them on the backend. See [Render deployment](CONTAINER.md#render-web-service) for hosted configuration and switching modes.

## Lifecycle and recovery

The worker starts with an immediate pass. It handles webhooks, pending payments, refunds, rollovers, receipts, notifications, FX refresh, batch closure, unpaid reservations and rate limits in that order. Each operation gets a fresh session. Services commit their own changes. Closing a session rolls back unfinished transactions before the next job. The embedded task shares the API pool and provider instances. The standalone process owns its pool. Each pool permits five connections plus five overflow connections. Budget for all processes and temporary deployment overlap. The worker checks out no connection during idle waits.

PostgreSQL row locks with `SKIP LOCKED`, durable retry times, unique keys and conditional writes coordinate workers without session-level advisory locks or a permanent leader. No database connection affinity is needed for worker coordination. Payment and refund claims, webhook processing and notification sends use two-minute leases. Interrupted refunds resume verification. An expired send goes to review because delivery may already have occurred. Do not blindly resend it. PDF rendering runs in a thread after committing a five-minute claim shared with downloads and document delivery. A concurrent download can receive HTTP 503 until the receipt is ready. A cancelled render thread may finish computing, but only the async caller can persist the PDF.

Shutdown stops new claims, waits for the current operation, then cancels and awaits remaining work before disposing the owned engine. Durable claims recover on a later pass. Failed operations back off independently, doubling to at most one hour. Database retry schedules and review rules still apply. A restart resets process-local backoff and diagnostics.

## Monitoring

Public `GET /health/live` and `GET /health/ready` check the API and database. Provider failures do not change those checks. An owner with `audit_logs.read` can use a bearer token at `GET /health/worker` to inspect the current API process. It reports enabled/running, UTC completion and success times, the last error class and consecutive failed passes. Successful passes reset the counter and retain the last error class. A pass with jobs still backing off does not advance the success time. A disabled API cannot report on a separate worker.

If enabled but stopped, inspect “Worker terminated unexpectedly” and restart the affected process after correcting the cause. For stale progress, inspect operation names, durations, sanitized frames and failure counts in JSON logs. Check database connectivity, credentials, provider availability, due times and review queues. Counts represent handled records, including business decisions such as holding a job for review. Idle polls are quiet.

Run `uv run pytest -q` with an isolated `TEST_DATABASE_URL` for database `sph_market_test` and role `sph_market_test_user`. Never point tests at operational data.
