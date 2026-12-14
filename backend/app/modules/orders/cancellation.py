from datetime import UTC, datetime
from decimal import Decimal
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import ConflictError, PermissionDeniedError
from app.modules.audit.service import record_audit
from app.modules.catalogue.models import ProductVariant
from app.modules.notifications.service import queue_event
from app.modules.orders.models import Order, OrderItem
from app.modules.payments.models import Payment
from app.modules.refunds.service import lock_order


async def cancel_order(
    session: AsyncSession,
    identifier: UUID,
    reason: str,
    initiator: str,
    actor_id: UUID,
    *,
    is_owner: bool,
    expected_version: int | None = None,
) -> Order:
    if not reason.strip() or initiator not in {"customer", "business"}:
        raise ValueError("Cancellation reason and initiator are required")
    order = await lock_order(session, identifier)
    if order.status == "cancelled":
        if (
            order.cancellation_reason == reason
            and order.cancellation_initiator == initiator
        ):
            return order
        raise ConflictError("Order was already cancelled with different terms")
    if expected_version is not None and order.version != expected_version:
        raise ConflictError("Order version changed")
    if order.status not in {"pending", "confirmed"}:
        raise ConflictError("Order is committed or ineligible for cancellation")
    payments = (
        await session.scalars(
            select(Payment)
            .where(Payment.order_id == order.id)
            .order_by(Payment.id)
            .with_for_update()
        )
    ).all()
    if any(
        payment.status == "pending" or payment.requires_review for payment in payments
    ):
        raise ConflictError(
            "Unresolved payment attempts must be reconciled before cancellation"
        )
    paid = any(payment.applied_amount > Decimal(0) for payment in payments)
    if (paid or initiator == "business") and not is_owner:
        raise PermissionDeniedError("Owner authorization is required")
    items = (
        await session.scalars(
            select(OrderItem)
            .where(OrderItem.order_id == order.id)
            .order_by(OrderItem.variant_id)
            .with_for_update()
        )
    ).all()
    for item in items:
        if item.reservation_status == "reserved":
            if paid:
                raise ConflictError(
                    "Paid stock reservation requires explicit inventory disposition"
                )
            variant = await session.scalar(
                select(ProductVariant)
                .where(ProductVariant.id == item.variant_id)
                .with_for_update()
            )
            variant.stock_quantity += item.quantity
            item.reservation_status = "released"
    order.status = "cancelled"
    order.cancelled_at = datetime.now(UTC)
    order.cancellation_reason = reason
    order.cancellation_initiator = initiator
    order.version += 1
    order.financial_version += 1
    await record_audit(
        session,
        actor_type="user",
        actor_id=actor_id,
        action="orders.cancelled",
        entity_type="orders",
        entity_id=str(order.id),
        new_values={"initiator": initiator, "reason": reason, "paid": paid},
    )
    await queue_event(session, order, "order_cancelled", str(order.id))
    await session.commit()
    return order
