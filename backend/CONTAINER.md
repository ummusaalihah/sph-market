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
