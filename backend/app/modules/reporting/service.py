"""Read-only reports derived from transactional records."""

from collections import defaultdict
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.catalogue.models import ProductVariant
from app.modules.inventory.models import IncomingStock
from app.modules.orders.models import Order
from app.modules.payments.models import Payment
from app.modules.procurement.models import (
    MoqCampaign,
    ProcurementBatch,
    ProcurementLine,
    ProcurementReceipt,
)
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


async def dashboard_overview(session: AsyncSession, start: datetime, end: datetime, batch_id=None) -> dict:
    orders = await orders_report(session, start, end, batch_id=batch_id)
    procurement = await procurement_report(session, batch_id=batch_id)
    ready = await session.scalar(select(func.count()).select_from(Order).where(Order.status == "ready", Order.fulfilment_method == "pickup"))
    available = await session.scalar(select(func.coalesce(func.sum(ProductVariant.stock_quantity), 0)))
    stock_alerts = await session.scalar(select(func.count()).select_from(ProductVariant).where(ProductVariant.is_active.is_(True), ProductVariant.stock_quantity <= 0))
    incoming = await session.scalar(select(func.coalesce(func.sum(IncomingStock.expected_quantity - IncomingStock.received_quantity), 0)).where(IncomingStock.status.in_(("expected", "partially_received"))))
    payments = select(func.count()).select_from(Payment).where(Payment.status == "successful", Payment.applied_amount > 0, Payment.applied_at >= start, Payment.applied_at < end)
    outstanding = select(func.count()).select_from(Order).where(Order.status.in_(COLLECTIBLE))
    refunds = select(func.count()).select_from(Refund).where(Refund.status.in_(("pending", "approved", "processing", "partially_processed", "failed")))
    review = select(func.count()).select_from(Payment).where(Payment.requires_review.is_(True))
    return {"orders": orders, "procurement": procurement, "accepted_payment_count": int(await session.scalar(payments) or 0), "collectible_order_count": int(await session.scalar(outstanding) or 0), "active_refund_obligation_count": int(await session.scalar(refunds) or 0), "payment_reconciliation_count": int(await session.scalar(review) or 0), "orders_awaiting_collection": int(ready or 0), "available_stock_units": int(available or 0), "incoming_stock_units": int(incoming or 0), "out_of_stock_variants": int(stock_alerts or 0)}
