# ruff: noqa: B008
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import load_only

from app.core.exceptions import ResourceNotFoundError
from app.db.session import get_db
from app.modules.catalogue.router import staff_permission
from app.modules.identity.dependencies import require_permission
from app.modules.identity.models import User
from app.modules.notifications.models import Notification
from app.modules.notifications.service import mark_manual_followup, retry_notification
from app.modules.orders.models import Order

router = APIRouter(tags=["notifications"])


_SUMMARY_FIELDS = (
    Notification.id,
    Notification.order_id,
    Notification.recipient_phone,
    Notification.event_type,
    Notification.template_name,
    Notification.template_language,
    Notification.status,
    Notification.attempt_count,
    Notification.requires_review,
    Notification.last_error,
    Notification.sent_at,
    Notification.delivered_at,
    Notification.read_at,
    Notification.created_at,
)


class ReconcileRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    action: Literal["manual_followup"]
    reason: str = Field(min_length=3, max_length=500)


def present(row: Notification, order: Order | None = None) -> dict:
    phone = row.recipient_phone
    return {
        "id": row.id,
        "order_id": row.order_id,
        "order_reference": order.reference if order else None,
        "customer_name": order.customer_name if order else None,
        "event_type": row.event_type,
        "template_name": row.template_name,
        "template_language": row.template_language,
        "recipient_phone": "***" + phone[-4:],
        "status": row.status,
        "attempt_count": row.attempt_count,
        "requires_review": row.requires_review,
        "last_error": row.last_error,
        "sent_at": row.sent_at,
        "delivered_at": row.delivered_at,
        "read_at": row.read_at,
        "created_at": row.created_at,
    }


@router.get("/admin/notifications")
async def list_notifications(
    order_id: UUID | None = None,
    customer_id: UUID | None = None,
    event_type: str | None = None,
    status: str | None = None,
    limit: int = Query(20, ge=1, le=100),
    offset: int = Query(0, ge=0),
    session: AsyncSession = Depends(get_db),
    user: User = Depends(staff_permission("notifications.read")),
):
    query = select(Notification)
    if order_id:
        query = query.where(Notification.order_id == order_id)
    if customer_id:
        query = query.join(Order, Order.id == Notification.order_id).where(
            Order.customer_id == customer_id
        )
    if event_type:
        query = query.where(Notification.event_type == event_type)
    if status:
        query = query.where(Notification.status == status)
    total = await session.scalar(
        select(func.count()).select_from(
            query.with_only_columns(Notification.id).subquery()
        )
    )
    rows = (
        await session.scalars(
            query.options(load_only(*_SUMMARY_FIELDS, raiseload=True))
            .order_by(Notification.created_at.desc(), Notification.id)
            .limit(limit)
            .offset(offset)
        )
    ).all()
    orders = (
        {
            row.id: row
            for row in (
                await session.execute(
                    select(Order.id, Order.reference, Order.customer_name).where(
                        Order.id.in_([item.order_id for item in rows])
                    )
                )
            ).all()
        }
        if rows
        else {}
    )
    return {
        "items": [present(row, orders.get(row.order_id)) for row in rows],
        "total": int(total or 0),
        "limit": limit,
        "offset": offset,
    }


@router.get("/admin/notifications/{identifier}")
async def get_notification(
    identifier: UUID,
    session: AsyncSession = Depends(get_db),
    user: User = Depends(staff_permission("notifications.read")),
):
    row = await session.get(
        Notification,
        identifier,
        options=[
            load_only(
                *_SUMMARY_FIELDS, Notification.provider_message_id, raiseload=True
            )
        ],
    )
    if row is None:
        raise ResourceNotFoundError("Notification not found")
    result = present(
        row,
        (
            await session.execute(
                select(Order.id, Order.reference, Order.customer_name).where(
                    Order.id == row.order_id
                )
            )
        ).one_or_none(),
    )
    result["provider_message_id"] = row.provider_message_id
    return result


@router.post("/admin/notifications/{identifier}/retry", status_code=202)
async def retry(
    identifier: UUID,
    session: AsyncSession = Depends(get_db),
    user: User = Depends(staff_permission("notifications.retry")),
):
    return present(await retry_notification(session, identifier, user.id))


@router.post("/admin/notifications/{identifier}/reconcile")
async def reconcile(
    identifier: UUID,
    payload: ReconcileRequest,
    session: AsyncSession = Depends(get_db),
    user: User = Depends(require_permission("notifications.reconcile")),
):
    return present(
        await mark_manual_followup(session, identifier, user.id, payload.reason)
    )
