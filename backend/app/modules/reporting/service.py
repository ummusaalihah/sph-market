"""Read-only reports derived from transactional records."""

from collections import defaultdict
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal
from uuid import UUID
from zoneinfo import ZoneInfo

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.catalogue.models import Product, ProductVariant
from app.modules.inventory.models import IncomingStock
from app.modules.notifications.models import Notification
from app.modules.offers.models import PurchaseOffer
from app.modules.orders.models import Order, OrderItem
from app.modules.payments.models import Payment
from app.modules.payments.service import required_initial_payment
from app.modules.procurement.models import (
    MoqCampaign,
    ProcurementBatch,
    ProcurementLine,
    ProcurementReceipt,
)
from app.modules.procurement.service import _deadline_qualified_credit
from app.modules.refunds.models import Refund, RefundTransaction
from app.modules.rollovers.models import OrderRollover

LAGOS = ZoneInfo("Africa/Lagos")
ACTIVE = ("pending", "confirmed", "procured", "in_transit", "ready")
COLLECTIBLE = ("confirmed", "procured", "in_transit", "ready")


def lagos_date_bounds(start_date: date, end_date: date) -> tuple[datetime, datetime]:
    days = (end_date - start_date).days + 1
    if days < 1 or days > 366:
        raise ValueError("Report date range must be 1 to 366 calendar days")
    start = datetime.combine(start_date, time.min, LAGOS).astimezone(UTC)
    end = datetime.combine(end_date + timedelta(days=1), time.min, LAGOS).astimezone(UTC)
    return start, end


def _add(target: dict[str, Decimal], currency: str, amount: Decimal | int | None) -> None:
    if amount is not None:
        target[currency] += Decimal(amount)


def _present(target: dict[str, Decimal]) -> dict[str, str]:
    return {currency: f"{amount:.2f}" for currency, amount in sorted(target.items())}


async def financial_report(session: AsyncSession, start: datetime, end: datetime) -> dict:
    period: dict[str, dict[str, Decimal]] = {key: defaultdict(Decimal) for key in ("verified_cash_received", "accepted_applied_payments", "completed_refunds", "unresolved_reconciliation_amounts", "rollover_credit", "orders_created_value")}
    current: dict[str, dict[str, Decimal]] = {key: defaultdict(Decimal) for key in ("active_refund_obligations", "unfulfilled_order_value", "collectible_balances")}

    payments = (await session.execute(select(Payment.status, Payment.actual_received_currency, Payment.actual_received_amount, Payment.applied_amount, Payment.currency, Payment.requires_review, Payment.paid_at, Payment.verified_at, Payment.applied_at).where(Payment.status == "successful", Payment.verified_at.is_not(None)))).all()
    for status, received_currency, received, applied, currency, review, paid_at, verified_at, applied_at in payments:
        received_at = paid_at or verified_at
        applied_on = applied_at or verified_at
        if received is not None and received_currency and received_at is not None and start <= received_at < end:
            _add(period["verified_cash_received"], received_currency, received)
            if review:
                _add(period["unresolved_reconciliation_amounts"], received_currency, received - applied)
        if applied and applied_on is not None and start <= applied_on < end:
            _add(period["accepted_applied_payments"], currency, applied)

    refunds = (await session.execute(select(RefundTransaction.amount, RefundTransaction.verified_at, Payment.currency).join(Payment, Payment.id == RefundTransaction.payment_id).where(RefundTransaction.status == "successful", RefundTransaction.verified_at.is_not(None)))).all()
    for amount, verified_at, currency in refunds:
        if verified_at is not None and start <= verified_at < end:
            _add(period["completed_refunds"], currency, amount)

    rollovers = (await session.execute(select(OrderRollover.credit_amount, OrderRollover.completed_at, Order.currency).join(Order, Order.id == OrderRollover.destination_order_id).where(OrderRollover.status == "completed"))).all()
    for amount, completed_at, currency in rollovers:
        if completed_at and start <= completed_at < end:
            _add(period["rollover_credit"], currency, amount)

    replacement_ids = select(OrderRollover.destination_order_id).where(OrderRollover.status == "completed", OrderRollover.destination_order_id.is_not(None))
    orders = (await session.execute(select(Order.id, Order.status, Order.total_amount, Order.currency, Order.created_at))).all()
    replacement_set = set((await session.scalars(replacement_ids)).all())
    collectible_ids = []
    for identifier, status, total, currency, created_at in orders:
        if identifier not in replacement_set and start <= created_at < end:
            _add(period["orders_created_value"], currency, total)
        if status in ACTIVE:
            _add(current["unfulfilled_order_value"], currency, total)
        if status in COLLECTIBLE:
            _add(current["collectible_balances"], currency, total)
            collectible_ids.append(identifier)

    if collectible_ids:
        credits = (await session.execute(select(Payment.currency, func.sum(Payment.applied_amount)).where(Payment.order_id.in_(collectible_ids)).group_by(Payment.currency))).all()
        for currency, amount in credits:
            _add(current["collectible_balances"], currency, -amount)
        transferred = (await session.execute(select(Order.currency, func.sum(OrderRollover.credit_amount)).join(Order, Order.id == OrderRollover.destination_order_id).where(OrderRollover.destination_order_id.in_(collectible_ids), OrderRollover.status == "completed").group_by(Order.currency))).all()
        for currency, amount in transferred:
            _add(current["collectible_balances"], currency, -amount)
        returned = (await session.execute(select(Order.currency, func.sum(RefundTransaction.amount)).join(Refund, Refund.id == RefundTransaction.refund_id).join(Order, Order.id == Refund.order_id).where(Refund.order_id.in_(collectible_ids), RefundTransaction.status == "successful").group_by(Order.currency))).all()
        for currency, amount in returned:
            _add(current["collectible_balances"], currency, amount)

    active_refunds = (await session.execute(select(Refund.id, Refund.refund_amount, Order.currency).join(Order, Order.id == Refund.order_id).where(Refund.status.in_(("pending", "approved", "processing", "partially_processed", "failed"))))).all()
    refund_ids = [identifier for identifier, _, _ in active_refunds]
    refunded = dict((await session.execute(select(RefundTransaction.refund_id, func.sum(RefundTransaction.amount)).where(RefundTransaction.refund_id.in_(refund_ids), RefundTransaction.status == "successful").group_by(RefundTransaction.refund_id))).all()) if refund_ids else {}
    for identifier, amount, currency in active_refunds:
        _add(current["active_refund_obligations"], currency, max(Decimal(0), amount - Decimal(refunded.get(identifier, 0))))

    return {"period": {key: _present(value) for key, value in period.items()}, "current": {key: _present(value) for key, value in current.items()}, "timezone": "Africa/Lagos", "period_start": start, "period_end_exclusive": end}


async def activity_series(
    session: AsyncSession, start: datetime, end: datetime
) -> dict:
    """Daily operational counts in the same Lagos date bounds as reports."""
    order_day = func.date(func.timezone("Africa/Lagos", Order.created_at))
    cash_time = func.coalesce(Payment.paid_at, Payment.verified_at)
    cash_day = func.date(func.timezone("Africa/Lagos", cash_time))
    applied_time = func.coalesce(Payment.applied_at, Payment.verified_at)
    applied_day = func.date(func.timezone("Africa/Lagos", applied_time))
    orders = dict(
        (
            await session.execute(
                select(order_day, func.count(Order.id))
                .where(Order.created_at >= start, Order.created_at < end)
                .group_by(order_day)
            )
        ).all()
    )
    verified = dict(
        (
            await session.execute(
                select(cash_day, func.count(Payment.id))
                .where(
                    Payment.status == "successful",
                    Payment.verified_at.is_not(None),
                    Payment.actual_received_amount.is_not(None),
                    cash_time >= start,
                    cash_time < end,
                )
                .group_by(cash_day)
            )
        ).all()
    )
    applied = dict(
        (
            await session.execute(
                select(applied_day, func.count(Payment.id))
                .where(
                    Payment.status == "successful",
                    Payment.applied_amount > 0,
                    applied_time >= start,
                    applied_time < end,
                )
                .group_by(applied_day)
            )
        ).all()
    )
    day = start.astimezone(LAGOS).date()
    last = end.astimezone(LAGOS).date()
    days = []
    while day < last:
        days.append(
            {
                "date": day.isoformat(),
                "orders_created": int(orders.get(day, 0)),
                "verified_receipts": int(verified.get(day, 0)),
                "accepted_payments": int(applied.get(day, 0)),
            }
        )
        day += timedelta(days=1)
    return {"timezone": "Africa/Lagos", "days": days}


async def cash_refund_series(session: AsyncSession, start: datetime, end: datetime) -> dict:
    """Verified provider cash and completed refunds by Lagos day and currency."""
    cash_time = func.coalesce(Payment.paid_at, Payment.verified_at)
    cash_day = func.date(func.timezone("Africa/Lagos", cash_time))
    refund_day = func.date(func.timezone("Africa/Lagos", RefundTransaction.verified_at))
    cash_rows = (await session.execute(
        select(cash_day, Payment.actual_received_currency, func.sum(Payment.actual_received_amount))
        .where(
            Payment.status == "successful", Payment.verified_at.is_not(None),
            Payment.actual_received_currency.is_not(None), Payment.actual_received_amount.is_not(None),
            cash_time >= start, cash_time < end,
        ).group_by(cash_day, Payment.actual_received_currency)
    )).all()
    refund_rows = (await session.execute(
        select(refund_day, Payment.currency, func.sum(RefundTransaction.amount))
        .join(Payment, Payment.id == RefundTransaction.payment_id)
        .where(
            RefundTransaction.status == "successful", RefundTransaction.verified_at.is_not(None),
            RefundTransaction.verified_at >= start, RefundTransaction.verified_at < end,
        ).group_by(refund_day, Payment.currency)
    )).all()
    cash = {(day, currency): amount for day, currency, amount in cash_rows}
    refunds = {(day, currency): amount for day, currency, amount in refund_rows}
    currencies = sorted({currency for _, currency in cash} | {currency for _, currency in refunds})
    days = []
    day = start.astimezone(LAGOS).date()
    last = end.astimezone(LAGOS).date()
    while day < last:
        days.append({
            "date": day.isoformat(),
            "cash": {currency: f"{cash.get((day, currency), Decimal(0)):.2f}" for currency in currencies},
            "refunds": {currency: f"{refunds.get((day, currency), Decimal(0)):.2f}" for currency in currencies},
        })
        day += timedelta(days=1)
    return {"timezone": "Africa/Lagos", "currencies": currencies, "days": days}


async def orders_report(session: AsyncSession, start: datetime, end: datetime, status: str | None = None, batch_id=None) -> dict:
    query = select(Order.status, Order.currency, func.count(Order.id), func.sum(Order.total_amount)).where(Order.created_at >= start, Order.created_at < end)
    if status:
        query = query.where(Order.status == status)
    if batch_id:
        query = query.where(Order.batch_id == batch_id)
    rows = (await session.execute(query.group_by(Order.status, Order.currency).order_by(Order.status, Order.currency))).all()
    return {"groups": [{"status": state, "currency": currency, "count": count, "order_value": f"{value:.2f}"} for state, currency, count, value in rows], "total_orders": sum(row[2] for row in rows)}


async def procurement_report(session: AsyncSession, batch_id=None) -> dict:
    batches = select(ProcurementBatch.status, func.count(ProcurementBatch.id)).group_by(ProcurementBatch.status)
    campaigns = select(MoqCampaign.status, func.count(MoqCampaign.id)).group_by(MoqCampaign.status)
    lines = select(func.coalesce(func.sum(ProcurementLine.quantity), 0))
    receipts = select(func.coalesce(func.sum(ProcurementReceipt.received_quantity), 0))
    if batch_id:
        batches = batches.where(ProcurementBatch.id == batch_id)
        campaigns = campaigns.where(MoqCampaign.batch_id == batch_id)
        lines = lines.where(ProcurementLine.batch_id == batch_id)
        receipts = receipts.where(ProcurementReceipt.batch_id == batch_id)
    return {"batches_by_status": dict((await session.execute(batches)).all()), "campaigns_by_status": dict((await session.execute(campaigns)).all()), "finalized_quantity": int(await session.scalar(lines) or 0), "received_quantity": int(await session.scalar(receipts) or 0)}


async def procurement_summary(
    session: AsyncSession, batch_id=None, campaign_id=None, search: str | None = None
) -> dict:
    """Supplier quantities, separated by batch, offer and variant.

    Open batches report provisional demand. Finalized batches use frozen lines;
    historical orders never change their committed supplier quantity.
    """
    batch_query = select(ProcurementBatch).order_by(ProcurementBatch.closes_at, ProcurementBatch.id)
    if batch_id:
        batch_query = batch_query.where(ProcurementBatch.id == batch_id)
    batches = (await session.scalars(batch_query)).all()
    if not batches:
        return {"items": [], "totals": {"products": 0, "variants": 0, "ordered_units": 0, "payment_qualified_units": 0, "pending_units": 0, "final_units": 0, "received_units": 0}, "as_of": datetime.now(UTC)}
    batch_map = {batch.id: batch for batch in batches}
    ids = list(batch_map)
    campaigns = {row.id: row for row in (await session.scalars(select(MoqCampaign).where(MoqCampaign.batch_id.in_(ids)))).all()}
    names = {
        variant_id: (variant_name, sku, product_name, product_id)
        for variant_id, variant_name, sku, product_name, product_id in
        (await session.execute(select(ProductVariant.id, ProductVariant.name, ProductVariant.sku, Product.name, Product.id).join(Product, Product.id == ProductVariant.product_id))).all()
    }
    rows: dict[tuple, dict] = {}

    def item_for(batch, offer_id, variant_id, campaign_id):
        key = (batch.id, offer_id, variant_id, campaign_id)
        if key not in rows:
            variant_name, sku, product_name, product_id = names.get(variant_id, ("Unknown variant", "", "Unknown product", None))
            campaign = campaigns.get(campaign_id)
            rows[key] = {
                "batch_id": str(batch.id), "batch_reference": batch.reference,
                "batch_name": batch.name, "batch_status": batch.status,
                "shipping_method": batch.shipping_method, "closes_at": batch.closes_at,
                "product_name": product_name, "product_id": str(product_id) if product_id else None,
                "variant_name": variant_name, "sku": sku,
                "variant_id": str(variant_id), "offer_id": str(offer_id),
                "campaign_id": str(campaign_id) if campaign_id else None,
                "campaign_name": campaign.name if campaign else None,
                "qualification_mode": campaign.qualification_mode if campaign else None,
                "campaign_minimum": campaign.min_quantity if campaign else None,
                "ordered_units": 0, "payment_qualified_units": 0, "pending_units": 0,
                "final_units": None if batch.status in ("draft", "open") else 0,
                "received_units": None if batch.status in ("draft", "open") else 0,
            }
        return rows[key]

    order_rows = (await session.execute(select(Order, OrderItem).join(OrderItem, OrderItem.order_id == Order.id).where(Order.batch_id.in_(ids)).order_by(Order.id, OrderItem.id))).all()
    orders = {order.id: order for order, _ in order_rows}
    qualified = {}
    for order in orders.values():
        batch = batch_map[order.batch_id]
        if batch.status in ("draft", "open") and order.status == "confirmed":
            credited = await _deadline_qualified_credit(session, order, batch.closes_at)
            qualified[order.id] = credited >= required_initial_payment(order.total_amount, order.required_deposit_percentage)
        else:
            qualified[order.id] = order.procurement_qualified_at is not None
    for order, order_item in order_rows:
        batch = batch_map[order.batch_id]
        row = item_for(batch, order_item.offer_id, order_item.variant_id, order.moq_campaign_id)
        row["ordered_units"] += order_item.quantity
        if qualified[order.id]:
            row["payment_qualified_units"] += order_item.quantity

    frozen = (await session.scalars(select(ProcurementLine).where(ProcurementLine.batch_id.in_(ids)))).all()
    for line in frozen:
        row = item_for(batch_map[line.batch_id], line.offer_id, line.variant_id, line.campaign_id)
        row["final_units"] = line.quantity
    receipts = {
        (batch_key, variant_key): quantity
        for batch_key, variant_key, quantity in
        (await session.execute(select(ProcurementReceipt.batch_id, ProcurementReceipt.variant_id, ProcurementReceipt.received_quantity).where(ProcurementReceipt.batch_id.in_(ids)))).all()
    }
    items = sorted(rows.values(), key=lambda row: (row["batch_reference"], row["product_name"], row["variant_name"], row["campaign_name"] or "", row["offer_id"]))
    if campaign_id:
        items = [row for row in items if row["campaign_id"] == str(campaign_id)]
    if search:
        term = search.strip().casefold()
        items = [row for row in items if term in row["product_name"].casefold() or term in row["variant_name"].casefold() or term in row["sku"].casefold()]
    receipt_seen = set()
    for row in items:
        row["pending_units"] = row["ordered_units"] - row["payment_qualified_units"]
        if row["received_units"] is not None:
            receipt_key = (UUID(row["batch_id"]), UUID(row["variant_id"]))
            row["received_units"] = int(receipts.get(receipt_key, 0)) if receipt_key not in receipt_seen else None
            receipt_seen.add(receipt_key)
    totals = {
        "products": len({(row["batch_id"], row["product_id"]) for row in items}),
        "variants": len({(row["batch_id"], row["variant_id"]) for row in items}),
        "ordered_units": sum(row["ordered_units"] for row in items),
        "payment_qualified_units": sum(row["payment_qualified_units"] for row in items),
        "pending_units": sum(row["pending_units"] for row in items),
        "final_units": sum(row["final_units"] or 0 for row in items),
        "received_units": sum(row["received_units"] or 0 for row in items),
    }
    return {"items": items, "totals": totals, "as_of": datetime.now(UTC)}


async def dashboard_overview(session: AsyncSession, start: datetime, end: datetime, batch_id=None) -> dict:
    orders = await orders_report(session, start, end, batch_id=batch_id)
    procurement = await procurement_report(session, batch_id=batch_id)
    ready = await session.scalar(select(func.count()).select_from(Order).where(Order.status == "ready", Order.fulfilment_method == "pickup"))
    available = await session.scalar(select(func.coalesce(func.sum(ProductVariant.stock_quantity), 0)))
    stock_offer = select(PurchaseOffer.id).where(
        PurchaseOffer.variant_id == ProductVariant.id,
        PurchaseOffer.purchase_type == "in_stock",
        PurchaseOffer.is_active.is_(True),
    ).exists()
    stock_alerts = await session.scalar(
        select(func.count()).select_from(ProductVariant).where(
            ProductVariant.is_active.is_(True),
            ProductVariant.stock_quantity <= 0,
            stock_offer,
        )
    )
    incoming = await session.scalar(select(func.coalesce(func.sum(IncomingStock.expected_quantity - IncomingStock.received_quantity), 0)).where(IncomingStock.status.in_(("expected", "partially_received"))))
    payments = select(func.count()).select_from(Payment).where(Payment.status == "successful", Payment.applied_amount > 0, Payment.applied_at >= start, Payment.applied_at < end)
    outstanding = select(func.count()).select_from(Order).where(Order.status.in_(COLLECTIBLE))
    refunds = select(func.count()).select_from(Refund).where(Refund.status.in_(("pending", "approved", "processing", "partially_processed", "failed")))
    pending_refunds = select(func.count()).select_from(Refund).where(Refund.status == "pending")
    pending_prices = select(func.count()).select_from(PurchaseOffer).where(PurchaseOffer.pending_price.is_not(None))
    notification_review = select(func.count()).select_from(Notification).where(Notification.requires_review.is_(True))
    now = datetime.now(UTC)
    closing_batches = select(func.count()).select_from(ProcurementBatch).where(ProcurementBatch.status == "open", ProcurementBatch.closes_at > now, ProcurementBatch.closes_at <= now + timedelta(hours=48))
    review = select(func.count()).select_from(Payment).where(Payment.requires_review.is_(True))
    return {"orders": orders, "procurement": procurement, "accepted_payment_count": int(await session.scalar(payments) or 0), "collectible_order_count": int(await session.scalar(outstanding) or 0), "active_refund_obligation_count": int(await session.scalar(refunds) or 0), "pending_refund_approvals": int(await session.scalar(pending_refunds) or 0), "pending_pricing_approvals": int(await session.scalar(pending_prices) or 0), "notifications_needing_review": int(await session.scalar(notification_review) or 0), "batches_closing_soon": int(await session.scalar(closing_batches) or 0), "payment_reconciliation_count": int(await session.scalar(review) or 0), "orders_awaiting_collection": int(ready or 0), "available_stock_units": int(available or 0), "incoming_stock_units": int(incoming or 0), "out_of_stock_variants": int(stock_alerts or 0)}
