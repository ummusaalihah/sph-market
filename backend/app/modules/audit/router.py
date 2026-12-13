# ruff: noqa: B008

from uuid import UUID

from fastapi import APIRouter, Depends
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import ResourceNotFoundError
from app.db.session import get_db
from app.modules.audit.models import AuditLog
from app.modules.identity.dependencies import require_permission
from app.modules.identity.models import User

router = APIRouter(prefix="/admin/audit-logs", tags=["audit"])


def serialize(entry: AuditLog) -> dict:
    return {
        "id": entry.id,
        "actor_id": entry.actor_id,
        "customer_actor_id": entry.customer_actor_id,
        "actor_type": entry.actor_type,
        "action": entry.action,
        "entity_type": entry.entity_type,
        "entity_id": entry.entity_id,
        "old_values": entry.old_values,
        "new_values": entry.new_values,
        "description": entry.description,
        "request_id": entry.request_id,
        "created_at": entry.created_at,
    }


@router.get("")
async def list_audit_logs(
    limit: int = 20,
    offset: int = 0,
    session: AsyncSession = Depends(get_db),
    _: User = Depends(require_permission("audit_logs.read")),
):
    limit = min(max(limit, 1), 100)
    total = await session.scalar(select(func.count()).select_from(AuditLog))
    rows = (
        await session.execute(
            select(AuditLog)
            .order_by(AuditLog.created_at.desc())
            .limit(limit)
            .offset(offset)
        )
    ).scalars().all()
    return {
        "items": [serialize(entry) for entry in rows],
        "total": total or 0,
        "limit": limit,
        "offset": offset,
    }


@router.get("/{audit_id}")
async def get_audit_log(
    audit_id: UUID,
    session: AsyncSession = Depends(get_db),
    _: User = Depends(require_permission("audit_logs.read")),
):
    entry = await session.get(AuditLog, audit_id)
    if entry is None:
        raise ResourceNotFoundError()
    return serialize(entry)
