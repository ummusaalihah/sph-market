"""Run after migration: uv run python -m scripts.provision_m7_permissions."""

import asyncio

from app.core.config import settings
from app.db.session import create_engine, create_session_factory
from app.modules.refunds.permissions import provision_m7_permissions


async def main() -> None:
    engine = create_engine(settings)
    try:
        async with create_session_factory(engine)() as session:
            await provision_m7_permissions(session)
    finally:
        await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
