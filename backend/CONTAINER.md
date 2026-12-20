# Backend container

Set `POSTGRES_PASSWORD` and `CONTAINER_DATABASE_URL` in the root `.env` (do not commit it). The backend and Alembic use this same URL; for a hosted database, set it to the provider's pooler endpoint. The local Compose database URL uses `db:5432`; see the root `.env.example`. Host development uses `backend/.env` with `127.0.0.1:5433` as shown in `backend/.env.example`.

From the repository root:

```sh
docker compose build backend
docker compose up -d db backend
docker compose ps
curl -f http://127.0.0.1:8000/health/live
curl -f http://127.0.0.1:8000/health/ready
docker compose down
```

Container startup runs Alembic migrations, then provisions permissions for the existing `owner` and `worker` roles. On a new database, run migrations first, create the initial owner interactively, then start the backend:

```sh
docker compose run --rm backend alembic upgrade head
docker compose run --rm -it backend python -m scripts.bootstrap_owner --full-name "Owner Name" --username owner --email owner@example.com
docker compose up -d backend
```

The owner bootstrap prompts for a password and also creates the `owner` and `worker` roles. `docker compose down` leaves the named PostgreSQL volume intact. Do not use `down -v` for this environment.

## Render web service

1. Create a [Docker web service](https://render.com/docs/docker) from the repository. Set Root Directory to `backend`, Dockerfile Path to `./Dockerfile` and Docker Build Context Directory to `.`. Keep Docker Command empty. The image runs `./start.sh`, which upgrades Alembic, provisions permissions and starts Uvicorn on Render's `PORT`. Keep one Uvicorn process on small instances. Use `/health/live` as the health check path.
2. For an empty database, complete the initial migration and interactive owner bootstrap described above against the intended database before normal startup. For an existing deployment keep the current PostgreSQL pooler URL, JWT secret, storefront, storage and provider settings. This worker change needs no new migration or pre-deploy command.
3. In the web service Environment tab set the following backend variables. Supply `DATABASE_URL` in SQLAlchemy asyncpg format, `JWT_SECRET`, `PAYSTACK_SECRET_KEY`, the HTTPS `PAYSTACK_CALLBACK_URL` and the existing `PAYSTACK_WEBHOOK_SECRETS` JSON array through private service configuration. For WhatsApp delivery use `NOTIFICATION_PROVIDER=meta` with the Meta credentials, webhook secrets and approved templates listed in [.env.example](.env.example). Disabled delivery marks eligible messages for review. Production rejects mock providers.

```dotenv
APP_ENV=production
DEBUG=false
PAYMENT_PROVIDER=paystack
NOTIFICATION_PROVIDER=disabled
RUN_EMBEDDED_WORKER=true
WORKER_IDLE_INTERVAL_SECONDS=10
WORKER_ACTIVE_INTERVAL_SECONDS=1
WORKER_ERROR_INTERVAL_SECONDS=10
WORKER_SHUTDOWN_TIMEOUT_SECONDS=15
```

4. Deploy the web service. Check for “Worker started” in embedded mode, HTTP 200 from `/health/ready` and advancing completion times at the [owner-only worker endpoint](README.md#monitoring). The embedded process reuses the API connection pool. Review connection limits before adding replicas.

[Render Free web services](https://render.com/docs/free) spin down after 15 minutes without inbound traffic. All background processing pauses during sleep. Work resumes from PostgreSQL on wake, including overdue closure, reconciliation, expiring leases, pending receipts and eligible notifications. A batch may still await payment resolution. Request-time offer, checkout, stock, payment and rollover checks continue to enforce deadlines independently. Sleep can delay delivery and cleanup. Use an always-running worker when timing matters.

## Moving to a dedicated worker

Use the same migrated schema, image revision and backend provider settings. Start a Render background worker with Docker Command `python -m app.worker`. It owns a separate pool and runs no migrations. Verify standalone startup and work logs, then set `RUN_EMBEDDED_WORKER=false` on the API and redeploy it. Verify “Worker disabled” on the API. Brief overlap is supported by the [database claims](README.md#lifecycle-and-recovery). To switch back, enable and verify the embedded worker before stopping the dedicated service. Continue to run migrations only through web startup.
