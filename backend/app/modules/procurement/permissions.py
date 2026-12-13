from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.modules.identity.models import Permission, Role

WORKER = (
    "inventory.read",
    "inventory.adjust",
    "incoming_stock.create",
    "incoming_stock.update",
    "incoming_stock.receive",
    "incoming_stock.cancel",
    "batches.read",
    "batches.create",
    "batches.update",
    "batches.open",
    "batches.close",
    "moq_campaigns.read",
    "moq_campaigns.manage",
    "offers.read",
    "offers.create",
    "offers.update",
    "offers.activate",
    "offers.deactivate",
)
OWNER = (
    *WORKER,
    "batches.cancel",
    "moq_campaigns.cancel",
    "exchange_rates.read",
    "exchange_rates.update",
    "pricing.update",
    "pricing.approve",
)


async def provision_m3_permissions(session: AsyncSession):
    async with session.begin():
        await session.execute(text("SELECT pg_advisory_xact_lock(73481921)"))
        cache = {}
        for role_name, codes in (("owner", OWNER), ("worker", WORKER)):
            role = await session.scalar(
                select(Role)
                .options(selectinload(Role.permissions))
                .where(Role.name == role_name)
                .with_for_update()
            )
            if role is None:
                raise RuntimeError(f"Missing {role_name} role")
            existing = {permission.code for permission in role.permissions}
            for code in codes:
                if code not in existing:
                    permission = cache.get(code)
                    if permission is None:
                        permission = await session.scalar(
                            select(Permission).where(Permission.code == code)
                        )
                        if permission is None:
                            permission = Permission(code=code)
                            session.add(permission)
                        cache[code] = permission
                    role.permissions.append(permission)
                    existing.add(code)
