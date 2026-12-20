import asyncio

from fastapi import APIRouter, Depends, Request
from sqlalchemy import text

from app.core.exceptions import ProviderUnavailableError
from app.modules.identity.dependencies import require_permission
from app.worker import WorkerHealth

health_router = APIRouter(tags=["health"])


@health_router.get("/health/live")
async def liveness() -> dict[str, str]:
    return {"status": "ok"}


@health_router.get("/health/ready")
async def readiness(request: Request) -> dict[str, str]:
    engine = request.app.state.db_engine
    try:
        async with asyncio.timeout(2):
            async with engine.connect() as connection:
                await connection.execute(text("SELECT 1"))
    except Exception as exc:
        raise ProviderUnavailableError() from exc
    return {"status": "ok"}


@health_router.get(
    "/health/worker",
    dependencies=[Depends(require_permission("audit_logs.read"))],
)
async def worker_health(request: Request) -> WorkerHealth:
    return request.app.state.worker_health
