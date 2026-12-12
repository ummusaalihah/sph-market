# Backend container

Set `POSTGRES_PASSWORD` and `CONTAINER_DATABASE_URL` in the root `.env` (do not commit it). The container URL uses `db:5432`; see the root `.env.example`. Host development uses `backend/.env` with `127.0.0.1:5433` as shown in `backend/.env.example`. The database and roles must already exist.

From the repository root:

```sh
docker compose build backend
docker compose up -d db backend
docker compose exec backend alembic upgrade head
docker compose ps
curl -f http://127.0.0.1:8000/health/live
curl -f http://127.0.0.1:8000/health/ready
docker compose down
```

Migrations are an explicit step; container startup does not run them. `docker compose down` leaves the named PostgreSQL volume intact. Do not use `down -v` for this environment.
