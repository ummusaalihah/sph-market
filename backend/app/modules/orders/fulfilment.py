"""Order-level goods readiness and collection or delivery completion."""

from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.audit.service import record_audit
from app.modules.notifications.service import queue_event
from app.modules.orders.models import Order, OrderItem
from app.modules.payments.models import Payment
from app.modules.procurement.models import (
    MoqCampaign,
    ProcurementBatch,
    ProcurementLine,
    ProcurementReceipt,
)


async def mark_order_ready(
    session: AsyncSession,
    identifier: UUID,
    actor_id: UUID,
    expected_version: int | None = None,
) -> Order:
    order = await session.scalar(
        select(Order)
        .where(Order.id == identifier)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if (
        order is not None
        and expected_version is not None
        and order.version != expected_version
    ):
        raise ValueError("Order version conflict")
    if order is None or order.status not in {"confirmed", "procured", "in_transit"}:
        raise ValueError("Order is not eligible for readiness")
    items = (
        await session.scalars(
            select(OrderItem)
            .where(OrderItem.order_id == identifier)
            .order_by(OrderItem.id)
            .with_for_update()
        )
    ).all()
    if order.purchase_type == "in_stock":
        available = bool(items) and all(
            item.reservation_status == "committed" for item in items
        )
    else:
        batch = await session.get(ProcurementBatch, order.batch_id)
        campaign = (
            await session.get(MoqCampaign, order.moq_campaign_id)
            if order.moq_campaign_id
            else None
        )
        receipts = (
            await session.scalars(
                select(ProcurementReceipt).where(
                    ProcurementReceipt.batch_id == order.batch_id
                )
            )
        ).all()
        lines = (
            await session.scalars(
                select(ProcurementLine).where(
                    ProcurementLine.batch_id == order.batch_id
                )
            )
        ).all()
        frozen_offers = {line.offer_id for line in lines}
        available = (
            bool(items)
            and order.procurement_qualified_at is not None
            and batch is not None
            and batch.status == "arrived"
            and bool(receipts)
            and all(row.received_quantity == row.required_quantity for row in receipts)
            and all(item.offer_id in frozen_offers for item in items)
            and (campaign is None or campaign.status == "successful")
        )
    if not available:
        raise ValueError("Order goods are not fully available")
    order.status = "ready"
    order.version += 1
    await record_audit(
        session,
        actor_type="user",
        actor_id=actor_id,
        action="orders.ready",
        entity_type="orders",
        entity_id=str(identifier),
        new_values={"status": order.status},
    )
    await queue_event(session, order, "order_ready", str(order.id))
    await session.commit()
    return order


async def complete_order(
    session: AsyncSession,
    identifier: UUID,
    actor_id: UUID,
    expected_version: int | None = None,
) -> Order:
    order = await session.scalar(
        select(Order)
        .where(Order.id == identifier)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if (
        order is not None
        and expected_version is not None
        and order.version != expected_version
    ):
        raise ValueError("Order version conflict")
    if order is None or order.status != "ready":
        raise ValueError("Order is not ready or already completed")
    paid = await session.scalar(
        select(func.coalesce(func.sum(Payment.applied_amount), 0)).where(
            Payment.order_id == identifier,
            Payment.status == "successful",
            Payment.verified_at.is_not(None),
            Payment.requires_review.is_(False),
        )
    )
    if paid != order.total_amount:
        raise ValueError("Order requires verified full payment")
    order.status = "completed"
    order.completed_at = datetime.now(UTC)
    order.version += 1
    await record_audit(
        session,
        actor_type="user",
        actor_id=actor_id,
        action="orders.complete",
        entity_type="orders",
        entity_id=str(identifier),
        new_values={
            "status": order.status,
            "fulfilment_method": order.fulfilment_method,
        },
    )
    await session.commit()
    return order


async def change_fulfilment_method(
    session: AsyncSession,
    identifier: UUID,
    method: str,
    actor_id: UUID,
    expected_version: int | None = None,
) -> Order:
    order = await session.scalar(
        select(Order)
        .where(Order.id == identifier)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if order is None or order.status in {"cancelled", "expired", "completed", "rolled_over"}:
        raise ValueError("Order fulfilment method cannot be changed")
    if expected_version is not None and order.version != expected_version:
        raise ValueError("Order version conflict")
    if method not in {"pickup", "delivery"}:
        raise ValueError("Invalid fulfilment method")
    if method == order.fulfilment_method:
        return order
    previous = order.fulfilment_method
    order.fulfilment_method = method
    order.version += 1
    await record_audit(
        session,
        actor_type="user",
        actor_id=actor_id,
        action="orders.fulfilment_method",
        entity_type="orders",
        entity_id=str(identifier),
        old_values={"fulfilment_method": previous},
        new_values={"fulfilment_method": method},
    )
    await session.commit()
    return order
