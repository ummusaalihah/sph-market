from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.modules.identity.models import Permission, Role

CATALOGUE_PERMISSIONS = (
    "categories.manage",
    "products.read",
    "products.create",
    "products.update",
    "products.publish",
    "variants.manage",
    "product_images.manage",
)
OWNER_PERMISSIONS = (
    *CATALOGUE_PERMISSIONS,
    "products.delete",
    "settings.read",
    "settings.update",
)
WORKER_PERMISSIONS = CATALOGUE_PERMISSIONS


async def provision_m2_permissions(session: AsyncSession) -> None:
    async with session.begin():
        await session.execute(text("SELECT pg_advisory_xact_lock(73481921)"))
        roles = {}
        for name in ("owner", "worker"):
            role = await session.scalar(
                select(Role)
                .options(selectinload(Role.permissions))
                .where(Role.name == name)
                .with_for_update()
            )
            if role is None:
                raise RuntimeError(f"Missing {name} role; bootstrap identity first")
            roles[name] = role
        permission_cache = {}
        for name, codes in (
            ("owner", OWNER_PERMISSIONS),
            ("worker", WORKER_PERMISSIONS),
        ):
            role = roles[name]
            existing = {permission.code for permission in role.permissions}
            for code in codes:
                if code not in existing:
                    permission = permission_cache.get(code)
                    if permission is None:
                        permission = await session.scalar(
                            select(Permission).where(Permission.code == code)
                        )
                        if permission is None:
                            permission = Permission(code=code)
                            session.add(permission)
                        permission_cache[code] = permission
                    role.permissions.append(permission)
                    existing.add(code)
