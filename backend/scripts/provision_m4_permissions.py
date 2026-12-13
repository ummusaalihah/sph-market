import asyncio

from app.core.config import settings
from app.db.session import create_engine, create_session_factory
from app.modules.orders.permissions import provision_m4_permissions


async def main() -> None:
    engine = create_engine(settings)
    try:
        factory = create_session_factory(engine)
        async with factory() as session:
            await provision_m4_permissions(session)
    finally:
        await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
