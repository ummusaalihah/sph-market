"""Recoverable expired-batch closure using the existing database worker."""

from datetime import UTC, datetime

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.orders.models import Order
from app.modules.payments.models import Payment, WebhookInbox
from app.modules.procurement.models import ProcurementBatch
from app.modules.procurement.service import close_batch


async def close_expired_batch(session: AsyncSession) -> int:
    pending_payment = (
        select(Payment.id)
        .join(Order, Order.id == Payment.order_id)
        .where(Order.batch_id == ProcurementBatch.id, Payment.status == "pending")
        .exists()
    )
    pending_webhook = (
        select(WebhookInbox.id)
        .join(Payment, func.coalesce(Payment.combined_reference,Payment.reference) == WebhookInbox.reference)
        .join(Order, Order.id == Payment.order_id)
        .where(
            Order.batch_id == ProcurementBatch.id,
            WebhookInbox.status.in_(("pending", "processing", "retry")),
        )
        .exists()
    )
    batch_id = await session.scalar(
        select(ProcurementBatch.id)
        .where(
            ProcurementBatch.status == "open",
            ProcurementBatch.closes_at <= datetime.now(UTC),
            ~pending_payment,
            ~pending_webhook,
        )
        .order_by(ProcurementBatch.closes_at, ProcurementBatch.id)
        .limit(1)
        .with_for_update(skip_locked=True)
    )
    if batch_id is None:
        await session.rollback()
        return 0
    try:
        await close_batch(session, batch_id, None)
    except ValueError:
        await session.rollback()
        return 0
    return 1
