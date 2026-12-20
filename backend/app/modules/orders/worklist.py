"""One filtered order set for the staff list and operational exports."""

from datetime import date, datetime, time, timedelta
from decimal import Decimal
from uuid import UUID
from zoneinfo import ZoneInfo

from fastapi import HTTPException
from sqlalchemy import String, case, cast, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.orders.models import Order, OrderItem
from app.modules.payments.models import Payment
from app.modules.procurement.models import MoqCampaign, ProcurementBatch
from app.modules.refunds.models import Refund, RefundTransaction
from app.modules.rollovers.models import OrderRollover

WAT = ZoneInfo("Africa/Lagos")


def order_set(
    search: str | None = None,
    status: str | None = None,
    batch_id: UUID | None = None,
    sales: bool = False,
    without_campaign: bool = False,
    customer_id: UUID | None = None,
    variant_id: UUID | None = None,
    campaign_id: UUID | None = None,
    purchase_type: str | None = None,
    shipping: str | None = None,
    method: str | None = None,
    product: str | None = None,
    payment_state: str | None = None,
    start_date: date | None = None,
    end_date: date | None = None,
):
    if start_date and end_date and start_date > end_date:
        raise HTTPException(422, "End date must follow start date")

    def summed(column, *where):
        return func.coalesce(
            select(func.sum(column)).where(*where).correlate(Order).scalar_subquery(), 0
        )

    credit = (
        summed(Payment.applied_amount, Payment.order_id == Order.id)
        + summed(
            OrderRollover.credit_amount,
            OrderRollover.destination_order_id == Order.id,
            OrderRollover.status == "completed",
        )
        - summed(
            OrderRollover.credit_amount,
            OrderRollover.source_order_id == Order.id,
            OrderRollover.status == "completed",
        )
        - summed(
            RefundTransaction.amount,
            RefundTransaction.refund_id == Refund.id,
            Refund.order_id == Order.id,
            RefundTransaction.status == "successful",
        )
    )
    review = (
        select(Payment.id)
        .where(Payment.order_id == Order.id, Payment.requires_review.is_(True))
        .exists()
    )
    checking = (
        select(Payment.id)
        .where(Payment.order_id == Order.id, Payment.status == "pending")
        .exists()
    )
    query = (
        select(
            Order.id,
            Order.batch_id,
            Order.moq_campaign_id,
            Order.reference,
            Order.customer_id,
            Order.customer_name,
            Order.status,
            Order.purchase_type,
            Order.created_at,
            Order.total_amount,
            Order.currency,
            Order.fulfilment_method,
            Order.quote_expires_at,
            ProcurementBatch.name.label("batch"),
            ProcurementBatch.reference.label("batch_reference"),
            ProcurementBatch.shipping_method,
            MoqCampaign.name.label("campaign"),
            Order.procurement_qualified_at,
            credit.label("paid_amount"),
            review.label("review"),
            checking.label("checking"),
        )
        .outerjoin(ProcurementBatch, ProcurementBatch.id == Order.batch_id)
        .outerjoin(MoqCampaign, MoqCampaign.id == Order.moq_campaign_id)
    )
    for column, value in [
        (Order.customer_id, customer_id),
        (Order.status, status),
        (Order.batch_id, batch_id),
        (Order.moq_campaign_id, campaign_id),
        (Order.purchase_type, purchase_type),
        (ProcurementBatch.shipping_method, shipping),
        (Order.fulfilment_method, method),
    ]:
        if value:
            query = query.where(column == value)
    if sales:
        query = query.where(
            Order.status.in_(
                ["confirmed", "procured", "in_transit", "ready", "completed"]
            )
        )
    if without_campaign:
        query = query.where(Order.moq_campaign_id.is_(None))
    if search:
        query = query.where(
            or_(
                *(
                    col.icontains(search.strip(), autoescape=True)
                    for col in [
                        Order.reference,
                        Order.customer_name,
                        Order.customer_phone,
                        Order.customer_email,
                    ]
                )
            )
        )
    if variant_id:
        query = query.where(
            select(OrderItem.id)
            .where(OrderItem.order_id == Order.id, OrderItem.variant_id == variant_id)
            .exists()
        )
    if product:
        query = query.where(
            select(OrderItem.id)
            .where(
                OrderItem.order_id == Order.id,
                or_(
                    *(
                        col.icontains(product.strip(), autoescape=True)
                        for col in [
                            OrderItem.product_name,
                            OrderItem.variant_name,
                            OrderItem.sku,
                        ]
                    )
                ),
            )
            .exists()
        )
    if start_date:
        query = query.where(
            Order.created_at >= datetime.combine(start_date, time.min, WAT)
        )
    if end_date and end_date < date.max:
        query = query.where(
            Order.created_at
            < datetime.combine(end_date + timedelta(days=1), time.min, WAT)
        )
    q = query.subquery().c
    state = case(
        (q.review, "Review required"),
        (q.checking, "Verifying"),
        (q.paid_amount >= q.total_amount, "Paid"),
        (q.paid_amount > 0, "Part paid"),
        (q.status.in_(["cancelled", "expired", "rolled_over"]), "Closed"),
        else_="Unpaid",
    )
    queue = case(
        (q.review, "review"),
        (q.checking, "verifying"),
        (q.status == "pending", "pending"),
        (
            q.status.in_(["procured", "in_transit", "awaiting_moq_resolution"]),
            "processing",
        ),
        (q.status.in_(["expired", "cancelled", "rolled_over"]), "closed"),
        else_=q.status,
    )
    result = select(*q, state.label("payment_state"), queue.label("queue"))
    if payment_state:
        result = result.where(state == payment_state)
    return result.subquery()


def filtered(orders, queue):
    query = select(orders)
    if queue:
        query = query.where(orders.c.queue == queue)
    return query.order_by(orders.c.created_at.desc(), orders.c.id)


async def items_by_order(session: AsyncSession, ids):
    groups = {}
    if ids:
        items = await session.execute(
            select(
                OrderItem.order_id,
                OrderItem.variant_id,
                OrderItem.product_name,
                OrderItem.variant_name,
                OrderItem.sku,
                OrderItem.quantity,
                OrderItem.unit_price,
                OrderItem.unit_shipping_fee,
                OrderItem.reservation_status,
            )
            .where(OrderItem.order_id.in_(ids))
            .order_by(OrderItem.order_id, OrderItem.sku, OrderItem.id)
        )
        for item in items.mappings():
            groups.setdefault(item["order_id"], []).append(dict(item))
    return groups


def balance(row):
    return max(Decimal(0), row.total_amount - row.paid_amount)


async def worklist(session, orders, queue, limit, offset, group_by=None):
    counts = dict(
        (
            await session.execute(
                select(orders.c.queue, func.count()).group_by(orders.c.queue)
            )
        ).all()
    )
    counts["all"] = sum(counts.values())
    if group_by:
        base = filtered(orders, queue).order_by(None).subquery()
        c = base.c
        groups = {
            "customer_id": (c.customer_id, c.customer_name),
            "batch_id": (c.batch_id, c.batch_reference),
            "campaign_id": (c.moq_campaign_id, c.campaign),
            "purchase_type": (c.purchase_type, c.purchase_type),
            "shipping": (c.shipping_method, c.shipping_method),
            "variant_id": (
                OrderItem.variant_id,
                OrderItem.product_name
                + " · "
                + OrderItem.variant_name
                + " · "
                + OrderItem.sku,
            ),
        }
        if group_by not in groups:
            raise HTTPException(422, "Unknown grouping")
        key, label = groups[group_by]
        group = (
            select(
                cast(key, String).label("key"),
                func.max(label).label("label"),
                func.count(func.distinct(c.id)).label("orders"),
                func.sum(OrderItem.quantity).label("units"),
            )
            .select_from(base)
            .join(OrderItem, OrderItem.order_id == c.id)
            .group_by(key)
        )
        total = await session.scalar(select(func.count()).select_from(group.subquery()))
        values = (
            (
                await session.execute(
                    group.order_by(func.max(label), key).offset(offset).limit(limit)
                )
            )
            .mappings()
            .all()
        )
        return {
            "items": values,
            "total": total,
            "limit": limit,
            "offset": offset,
            "counts": counts,
        }
    rows = (
        await session.execute(filtered(orders, queue).limit(limit).offset(offset))
    ).all()
    lines = await items_by_order(session, [r.id for r in rows])
    return {
        "items": [
            {
                **r._mapping,
                "paid_amount": f"{r.paid_amount:.2f}",
                "total_amount": f"{r.total_amount:.2f}",
                "outstanding_balance": f"{balance(r):.2f}",
                "lines": lines.get(r.id, []),
            }
            for r in rows
        ],
        "total": counts.get(queue or "all", 0),
        "counts": counts,
        "limit": limit,
        "offset": offset,
    }
