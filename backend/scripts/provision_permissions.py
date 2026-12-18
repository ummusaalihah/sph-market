"""Provision all approved milestone permissions after database migration.

Run after bootstrapping the owner:
    uv run python -m scripts.provision_permissions
"""

import asyncio

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.db.session import create_engine, create_session_factory
from app.modules.catalogue.permissions import provision_m2_permissions
from app.modules.notifications.permissions import provision_m8_permissions
from app.modules.orders.permissions import provision_m4_permissions
from app.modules.payments.permissions import provision_m5_permissions
from app.modules.procurement.permissions import provision_m3_permissions
from app.modules.procurement.permissions_m6 import provision_m6_permissions
from app.modules.refunds.permissions import provision_m7_permissions

PROVISIONERS = (
    provision_m2_permissions,
    provision_m3_permissions,
    provision_m4_permissions,
    provision_m5_permissions,
    provision_m6_permissions,
    provision_m7_permissions,
    provision_m8_permissions,
)


async def provision_all(session: AsyncSession) -> None:
    for provision in PROVISIONERS:
        await provision(session)


async def main() -> None:
    engine = create_engine(settings)
    try:
        async with create_session_factory(engine)() as session:
            await provision_all(session)
    finally:
        await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
