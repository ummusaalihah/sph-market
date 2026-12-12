import asyncio

from fastapi import APIRouter, Request
from sqlalchemy import text

from app.core.exceptions import ProviderUnavailableError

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
