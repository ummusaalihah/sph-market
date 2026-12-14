from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.audit.service import record_audit
from app.modules.rollovers.models import OrderRollover


async def expire_rollover_proposals(session: AsyncSession) -> int:
    now = datetime.now(UTC)
    rows = (await session.scalars(select(OrderRollover).where(OrderRollover.status == "pending", OrderRollover.expires_at <= now).order_by(OrderRollover.expires_at, OrderRollover.id).limit(100).with_for_update(skip_locked=True))).all()
    for row in rows:
        row.status = "expired"
        await record_audit(session, actor_type="system", action="rollovers.expire", entity_type="order_rollovers", entity_id=str(row.id), new_values={"status": "expired"})
    await session.commit()
    return len(rows)
