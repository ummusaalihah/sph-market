from uuid import UUID

from fastapi.encoders import jsonable_encoder
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import ResourceNotFoundError
from app.modules.audit.service import record_audit
from app.modules.settings.models import BusinessSettings


async def get_settings(session: AsyncSession, lock: bool = False) -> BusinessSettings:
    from sqlalchemy import select

    query = select(BusinessSettings).where(BusinessSettings.id == 1)
    if lock:
        query = query.with_for_update()
    settings = await session.scalar(query)
    if settings is None:
        raise ResourceNotFoundError("Business settings have not been seeded")
    return settings


async def update_settings(
    session: AsyncSession,
    changes: dict,
    *,
    actor_id: UUID | None,
    request_id: str | None = None,
) -> BusinessSettings:
    if not changes:
        raise ValueError("No settings supplied")
    settings = await get_settings(session, lock=True)
    old = {key: getattr(settings, key) for key in changes}
    for key, value in changes.items():
        if value is None:
            raise ValueError("Null is not a valid setting")
        if key == "preorder_deposit_percentage" and not 50 <= value <= 100:
            raise ValueError("Preorder deposit must be between 50 and 100")
        setattr(settings, key, value)
    settings.updated_by = actor_id
    await record_audit(
        session,
        actor_type="user",
        actor_id=actor_id,
        action="settings.update",
        entity_type="business_settings",
        entity_id="1",
        old_values=jsonable_encoder(old),
        new_values=jsonable_encoder(changes),
        request_id=request_id,
    )
    await session.commit()
    await session.refresh(settings)
    return settings
