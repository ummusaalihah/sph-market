"""M7 grants for existing owner and worker roles."""

from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.modules.identity.models import Permission, Role

WORKER = ("refunds.read", "refunds.request", "rollovers.read")
OWNER = (
    *WORKER,
    "refunds.approve",
    "refunds.process",
    "rollovers.propose",
    "rollovers.complete",
    "orders.cancel.paid",
)


async def provision_m7_permissions(session: AsyncSession) -> None:
    async with session.begin():
        await session.execute(text("SELECT pg_advisory_xact_lock(73481924)"))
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
                if code in existing:
                    continue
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
