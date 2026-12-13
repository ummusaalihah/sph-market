"""Provision M2 permissions after applying the M2 migration.

Run with: uv run python -m scripts.provision_m2_permissions
"""

import asyncio

from app.core.config import settings
from app.db.session import create_engine, create_session_factory
from app.modules.catalogue.permissions import provision_m2_permissions


async def main():
    engine = create_engine(settings)
    try:
        factory = create_session_factory(engine)
        async with factory() as session:
            await provision_m2_permissions(session)
    finally:
        await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
