"""M6 lifecycle grants added idempotently to existing roles."""

from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.modules.identity.models import Permission, Role

WORKER_GRANTS = (
    "batches.read",
    "batches.close",
    "batches.procure",
    "batches.ship",
    "batches.arrive",
    "moq_campaigns.read",
    "moq_campaigns.manage",
    "orders.read",
    "orders.fulfil",
)
OWNER_GRANTS = (*WORKER_GRANTS, "batches.cancel", "moq_campaigns.cancel")


async def provision_m6_permissions(session: AsyncSession) -> None:
    async with session.begin():
        await session.execute(text("SELECT pg_advisory_xact_lock(73481923)"))
        cache = {}
        for role_name, codes in (("owner", OWNER_GRANTS), ("worker", WORKER_GRANTS)):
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
