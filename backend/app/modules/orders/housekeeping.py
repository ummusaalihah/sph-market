import asyncio
import logging

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.modules.orders.service import clean_expired_rate_limits, release_expired_unpaid

logger = logging.getLogger(__name__)


async def run_housekeeping(factory: async_sessionmaker[AsyncSession]) -> None:
    while True:
        await asyncio.sleep(60)
        try:
            async with factory() as session:
                await release_expired_unpaid(session)
                await clean_expired_rate_limits(session)
        except Exception:
            logger.exception("M4 housekeeping failed")
