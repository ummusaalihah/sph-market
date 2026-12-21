"""Idempotent M8 operational and owner-only financial grants."""

from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.modules.identity.models import Permission, Role

WORKER = (
    "dashboard.read",
    "reports.orders.read",
    "reports.procurement.read",
    "notifications.read",
    "notifications.retry",
    "conversations.read",
    "conversations.respond",
)
OWNER = (
    *WORKER,
    "financial_reports.read",
    "notifications.reconcile",
    "conversations.assign",
    "conversations.simulate",
)


async def provision_m8_permissions(session: AsyncSession) -> None:
    async with session.begin():
        await session.execute(text("SELECT pg_advisory_xact_lock(73481925)"))
        cache = {}
        for role_name, codes in (("owner", OWNER), ("worker", WORKER)):
            role = await session.scalar(select(Role).options(selectinload(Role.permissions)).where(Role.name == role_name).with_for_update())
            if role is None:
                raise RuntimeError(f"Missing {role_name} role")
            existing = {permission.code for permission in role.permissions}
            for code in codes:
                if code in existing:
                    continue
                permission = cache.get(code)
                if permission is None:
                    permission = await session.scalar(select(Permission).where(Permission.code == code))
                    if permission is None:
                        permission = Permission(code=code)
                        session.add(permission)
                    cache[code] = permission
                role.permissions.append(permission)
                existing.add(code)
