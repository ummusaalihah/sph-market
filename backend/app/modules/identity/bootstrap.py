from datetime import UTC, datetime

from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.modules.identity.models import Permission, Role, User
from app.modules.identity.security import hash_password, validate_password

SYSTEM_PERMISSIONS = (
    "users.create",
    "users.read",
    "users.update",
    "users.change_role",
    "users.change_status",
    "users.reset_password",
    "roles.read",
    "permissions.read",
    "audit_logs.read",
)


async def bootstrap_owner(
    session: AsyncSession,
    *,
    full_name: str,
    username: str,
    email: str,
    password: str,
) -> User:
    validate_password(password)
    if '@' in username or not username.strip():
        raise ValueError('Owner username must be nonempty and must not contain @.')
    async with session.begin():
        await session.execute(text("SELECT pg_advisory_xact_lock(73481921)"))
        owner_role = await session.scalar(
            select(Role)
            .options(selectinload(Role.permissions))
            .where(Role.name == "owner")
            .with_for_update()
        )
        if owner_role is None:
            owner_role = Role(name="owner", is_system_role=True, permissions=[])
            session.add(owner_role)
            await session.flush()
        worker_role = await session.scalar(select(Role).where(Role.name == "worker"))
        if worker_role is None:
            session.add(Role(name="worker", is_system_role=True))
        permissions = []
        for code in SYSTEM_PERMISSIONS:
            permission = await session.scalar(
                select(Permission).where(Permission.code == code)
            )
            if permission is None:
                permission = Permission(code=code)
                session.add(permission)
            permissions.append(permission)
        owner_role.permissions = permissions
        existing = await session.scalar(
            select(User).where(User.role_id == owner_role.id).with_for_update()
        )
        if existing is not None:
            raise RuntimeError("The owner account already exists.")
        owner = User(
            full_name=full_name,
            username=username.strip(),
            email=email.strip().lower(),
            password_hash=hash_password(password),
            role=owner_role,
            password_changed_at=datetime.now(UTC),
        )
        session.add(owner)
        await session.flush()
    return owner
