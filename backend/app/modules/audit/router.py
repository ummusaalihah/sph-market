# ruff: noqa: B008

from datetime import date, datetime, time, timedelta
from uuid import UUID
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import ResourceNotFoundError
from app.db.session import get_db
from app.modules.audit.models import AuditLog
from app.modules.audit.service import sanitize
from app.modules.identity.dependencies import require_permission
from app.modules.identity.models import Role, User

router = APIRouter(prefix="/admin/audit-logs", tags=["audit"])


def serialize(entry: AuditLog, actor_name: str | None = None, actor_role: str | None = None) -> dict:
    return {
        "id": entry.id,
        "actor_id": entry.actor_id,
        "customer_actor_id": entry.customer_actor_id,
        "actor_type": entry.actor_type,
        "action": entry.action,
        "entity_type": entry.entity_type,
        "entity_id": entry.entity_id,
        "old_values": sanitize(entry.old_values),
        "new_values": sanitize(entry.new_values),
        "actor_name": actor_name,
        "actor_role": actor_role,
        "description": entry.description,
        "request_id": entry.request_id,
        "created_at": entry.created_at,
    }


@router.get("")
async def list_audit_logs(
    scope: str | None = None,
    actor: str | None = None,
    action: str | None = None,
    entity_type: str | None = None,
    entity_id: str | None = None,
    request_id: str | None = None,
    start_date: date | None = None,
    end_date: date | None = None,
    limit: int = Query(20, ge=1, le=100),
    offset: int = Query(0, ge=0),
    session: AsyncSession = Depends(get_db),
    _: User = Depends(require_permission("audit_logs.read")),
):
    if scope not in {None, "business", "security"}:
        raise HTTPException(422, "Unknown audit scope")
    if start_date and end_date and (end_date - start_date).days not in range(366):
        raise HTTPException(422, "Date range must be 1 to 366 Lagos days")
    filters = []
    if scope:
        filters.append(AuditLog.action.like("auth.%") if scope == "security" else ~AuditLog.action.like("auth.%"))
    if actor:
        matching = select(User.id).where(or_(User.full_name.ilike(f"%{actor.strip()}%"), User.username.ilike(f"%{actor.strip()}%")))
        filters.append(AuditLog.actor_id.in_(matching))
    if action:
        filters.append(AuditLog.action == action)
    if entity_type:
        filters.append(AuditLog.entity_type == entity_type)
    if entity_id:
        filters.append(AuditLog.entity_id == entity_id)
    if request_id:
        filters.append(AuditLog.request_id == request_id)
    lagos = ZoneInfo("Africa/Lagos")
    if start_date:
        filters.append(AuditLog.created_at >= datetime.combine(start_date, time.min, lagos))
    if end_date:
        filters.append(AuditLog.created_at < datetime.combine(end_date + timedelta(days=1), time.min, lagos))
    total = await session.scalar(select(func.count()).select_from(AuditLog).where(*filters))
    rows = (await session.execute(
        select(AuditLog, User.full_name, Role.name)
        .outerjoin(User, User.id == AuditLog.actor_id)
        .outerjoin(Role, Role.id == User.role_id)
        .where(*filters)
        .order_by(AuditLog.created_at.desc(), AuditLog.id)
        .limit(limit).offset(offset)
    )).all()
    return {
        "items": [serialize(entry, name, role) for entry, name, role in rows],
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
    actor = await session.get(User, entry.actor_id) if entry.actor_id else None
    role = await session.get(Role, actor.role_id) if actor else None
    return serialize(entry, actor.full_name if actor else None, role.name if role else None)
