"""Owner-only financial measures, shared by dashboard, exports and source records."""

from collections import defaultdict
from datetime import UTC, datetime
from decimal import Decimal
from zoneinfo import ZoneInfo

from sqlalchemy import select

from app.modules.orders.models import Order, OrderItem
from app.modules.payments.models import Payment
from app.modules.refunds.models import Refund, RefundTransaction
from app.modules.reporting.costs import OrderCost
from app.modules.rollovers.models import OrderRollover

LAGOS = ZoneInfo("Africa/Lagos")
COLLECTIBLE = ("confirmed", "procured", "in_transit", "ready")
ACTIVE = ("pending", *COLLECTIBLE)
# Each metric belongs to exactly one time basis. Subtotals overlap by design.
GROUPS = {
    "Sales and payments": {
        "orders_created_value": (
            "Orders placed",
            "Full original order value, including unpaid and cancelled orders. Excludes rollover replacements.",
        ),
        "accepted_applied_payments": (
            "Payments credited to orders",
            "Verified payment amounts applied during these dates, including payments on older orders. Excludes buyer fees and transfers.",
        ),
        "verified_cash_received": (
            "Customers paid",
            "Gross payments confirmed by the provider, including buyer fees and payments under review.",
        ),
    },
    "Payment breakdown": {
        "receipts_without_fee_data": (
            "Payments with unknown fees",
            "Already included in gross payments. Excluded from the known net until fee data is available.",
        ),
        "receipts_with_fee_data": (
            "Payments with known fees",
            "Gross payments less payments with missing fee information.",
        ),
        "provider_fees": (
            "Known processing fees",
            "Reported fees on those payments. The fee breakdown below shows who covered them.",
        ),
        "net_receipts": (
            "After known fees",
            "Payments with known fees minus their processing fees, before refunds. This may cover only part of the money received.",
        ),
        "buyer_fees": (
            "Fees paid by customers",
            "Verified charges above the requested payment that exactly match the reported fee.",
        ),
        "business_fees": (
            "Fees deducted from proceeds",
            "Reported fees on accepted payments where the customer paid exactly the requested amount.",
        ),
        "unassigned_fees": (
            "Fees with unclear payer",
            "Known fees where payment evidence does not establish who paid them.",
        ),
        "bank_settlements": (
            "Bank deposits",
            "Bank settlement records are unavailable. Provider verification alone does not confirm a bank deposit.",
        ),
    },
    "Refunds and transfers": {
        "completed_refunds": (
            "Refunds paid",
            "Successful refunds verified during these dates, including refunds on older orders.",
        ),
        "unresolved_reconciliation_amounts": (
            "Payments still under review",
            "Unapplied amounts from payments received in this period that still require review.",
        ),
        "rollover_credit": (
            "Credit moved to other orders",
            "Existing credit transferred to replacement orders during these dates. No new payment was collected.",
        ),
    },
    "Outstanding today": {
        "collectible_balances": (
            "Customers still owe",
            "Remaining balances on confirmed, procured, in-transit and ready orders. Excludes orders awaiting confirmation.",
        ),
        "active_refund_obligations": (
            "Refunds still owed",
            "Outstanding refund amounts after successful payouts, including failed payouts that still need action.",
        ),
        "unfulfilled_order_value": (
            "Orders awaiting fulfilment",
            "Full value of active orders, including amounts already paid. The four groups below divide this total by payment status.",
        ),
        "fully_paid_orders": (
            "Fully paid orders",
            "Full value of active orders already covered by payments or transferred credit.",
        ),
        "part_paid_orders": (
            "Partly paid orders",
            "Full order value where some credit has been applied and a balance remains.",
        ),
        "unpaid_orders": (
            "Confirmed orders without credit",
            "Full value of confirmed or progressing orders with no remaining credit.",
        ),
        "pending_orders": (
            "Awaiting confirmation",
            "Value of pending orders. These are excluded from the balance customers owe.",
        ),
    },
    "Completed sales and profitability": {
        "completed_sales": (
            "Completed sales",
            "Value of orders completed during these dates, including shipping charged to customers.",
        ),
        "shipping_charged": (
            "Shipping charged to customers",
            "Included in completed sales. This is the amount billed to buyers, not the carrier cost.",
        ),
        "estimated_goods_cost": (
            "Estimated goods cost",
            "Historical unit cost estimates multiplied by quantities. Unknown if any completed item lacks an estimate.",
        ),
        "goods_cost": (
            "Actual cost of goods",
            "Recorded purchase cost of the items in completed orders.",
        ),
        "freight_cost": (
            "International freight cost",
            "Actual shipping expense for completed orders, separate from shipping billed to customers.",
        ),
        "other_cost": (
            "Other procurement costs",
            "Other direct expenses recorded for completed orders.",
        ),
        "gross_profit": (
            "Gross profit",
            "Completed sales less cost of goods, international freight and other direct procurement costs. Before payment fees, tax and overhead.",
        ),
        "gross_margin": (
            "Gross margin",
            "Gross profit divided by completed sales, as a percentage. Undefined without sales.",
        ),
    },
}
CURRENT = "Outstanding today"
METRICS = {
    key: {
        "group": group,
        "title": name,
        "description": description,
        "scope": "current" if group == CURRENT else "period",
        "unit": "percent" if key == "gross_margin" else "money",
    }
    for group, items in GROUPS.items()
    for key, (name, description) in items.items()
}


def fee_type(payment):
    if (
        payment.applied_amount
        and not payment.requires_review
        and payment.currency == payment.actual_received_currency
    ):
        expected = payment.combined_total or payment.amount
        if payment.actual_received_amount == expected:
            return "business_fees"
        if (
            payment.provider == "paystack"
            and payment.actual_received_amount == expected + payment.provider_fee
        ):
            return "buyer_fees"
    return "unassigned_fees"


async def financial_report(
    session, start, end, *, metric=None, currency=None, offset=0
):
    totals = {k: defaultdict(Decimal) for k in METRICS}
    missing = defaultdict(set)
    currencies = set()
    details = []
    count = 0
    orders = {
        o.id: o
        for o in (
            await session.execute(
                select(
                    Order.id,
                    Order.reference,
                    Order.currency,
                    Order.status,
                    Order.total_amount,
                    Order.shipping_total,
                    Order.created_at,
                    Order.completed_at,
                )
            )
        ).all()
    }

    def add(key, order_id, value, when, reference=None, code=None, extra=None):
        nonlocal count
        order = orders[order_id]
        cur = code or order.currency
        currencies.add(cur)
        if value is None:
            missing[key].add(cur)
        else:
            totals[key][cur] += value
        if key == metric and (not currency or cur == currency):
            if offset <= count < offset + 25:
                details.append(
                    {
                        "id": str(order_id),
                        "order": order.reference,
                        "reference": reference,
                        "status": order.status,
                        "date": when,
                        "amount": f"{value:.2f}" if value is not None else None,
                        "currency": cur,
                        **(extra or {}),
                    }
                )
            count += 1

    credit = defaultdict(Decimal)
    payments = await session.execute(
        select(
            Payment.order_id,
            Payment.reference,
            Payment.combined_reference,
            Payment.combined_total,
            Payment.provider,
            Payment.amount,
            Payment.actual_received_currency,
            Payment.actual_received_amount,
            Payment.applied_amount,
            Payment.currency,
            Payment.requires_review,
            Payment.paid_at,
            Payment.verified_at,
            Payment.applied_at,
            Payment.provider_fee,
        )
        .where(Payment.status == "successful", Payment.verified_at.is_not(None))
        .order_by(Payment.created_at.desc(), Payment.id)
    )
    for p in payments:
        received = p.actual_received_amount
        received_at = p.paid_at or p.verified_at
        applied_at = p.applied_at or p.verified_at
        credit[p.order_id] += p.applied_amount
        if p.applied_amount and start <= applied_at < end:
            add(
                "accepted_applied_payments",
                p.order_id,
                p.applied_amount,
                applied_at,
                p.combined_reference or p.reference,
            )
        if (
            received is None
            or not p.actual_received_currency
            or not start <= received_at < end
        ):
            continue

        def receipt(key, value, p=p, at=received_at):
            add(
                key,
                p.order_id,
                value,
                at,
                p.reference,
                p.actual_received_currency,
                {"combined": bool(p.combined_reference)},
            )

        receipt("verified_cash_received", received)
        if p.provider_fee is None:
            receipt("receipts_without_fee_data", received)
        else:
            receipt("receipts_with_fee_data", received)
            receipt("provider_fees", p.provider_fee)
            receipt("net_receipts", received - p.provider_fee)
            if p.provider_fee:
                receipt(fee_type(p), p.provider_fee)
        if p.requires_review:
            receipt("unresolved_reconciliation_amounts", received - p.applied_amount)
    refunded = defaultdict(Decimal)
    for r in await session.execute(
        select(
            Refund.order_id,
            RefundTransaction.refund_id,
            RefundTransaction.reference,
            RefundTransaction.amount,
            RefundTransaction.verified_at,
        )
        .join(Refund, Refund.id == RefundTransaction.refund_id)
        .where(RefundTransaction.status == "successful")
        .order_by(RefundTransaction.id)
    ):
        refunded[r.refund_id] += r.amount
        credit[r.order_id] -= r.amount
        if r.verified_at and start <= r.verified_at < end:
            add("completed_refunds", r.order_id, r.amount, r.verified_at, r.reference)
    for r in await session.execute(
        select(
            Refund.id,
            Refund.order_id,
            Refund.reference,
            Refund.refund_amount,
            Refund.created_at,
        )
        .where(
            Refund.status.in_(
                ("pending", "approved", "processing", "partially_processed", "failed")
            )
        )
        .order_by(Refund.id)
    ):
        remaining = r.refund_amount - refunded[r.id]
        if remaining > 0:
            add(
                "active_refund_obligations",
                r.order_id,
                remaining,
                r.created_at,
                r.reference,
            )
    replacements = set()
    for r in await session.execute(
        select(
            OrderRollover.source_order_id,
            OrderRollover.destination_order_id,
            OrderRollover.credit_amount,
            OrderRollover.completed_at,
        )
        .where(
            OrderRollover.status == "completed",
            OrderRollover.destination_order_id.is_not(None),
        )
        .order_by(OrderRollover.id)
    ):
        replacements.add(r.destination_order_id)
        credit[r.destination_order_id] += r.credit_amount
        credit[r.source_order_id] -= r.credit_amount
        if r.completed_at and start <= r.completed_at < end:
            add(
                "rollover_credit",
                r.destination_order_id,
                r.credit_amount,
                r.completed_at,
                orders[r.source_order_id].reference,
            )

    costs = {
        c.order_id: c
        for c in await session.scalars(
            select(OrderCost)
            .join(Order, Order.id == OrderCost.order_id)
            .where(
                Order.completed_at >= start,
                Order.completed_at < end,
                Order.status == "completed",
            )
        )
    }
    coverage = defaultdict(lambda: {"completed": 0, "missing": 0})
    estimates = {}
    for oid, qty, cost in await session.execute(
        select(OrderItem.order_id, OrderItem.quantity, OrderItem.estimated_unit_cost)
        .join(Order, Order.id == OrderItem.order_id)
        .where(
            Order.status == "completed",
            Order.completed_at >= start,
            Order.completed_at < end,
        )
    ):
        prior = estimates.get(oid, Decimal(0))
        estimates[oid] = None if cost is None or prior is None else prior + qty * cost
    for o in sorted(
        orders.values(), key=lambda order: (order.created_at, order.id), reverse=True
    ):
        if o.id not in replacements and start <= o.created_at < end:
            add("orders_created_value", o.id, o.total_amount, o.created_at)
        if o.status in ACTIVE:
            due = max(Decimal(0), o.total_amount - credit[o.id])
            info = {"balance": f"{due:.2f}" if o.status in COLLECTIBLE else None}
            add(
                "unfulfilled_order_value",
                o.id,
                o.total_amount,
                o.created_at,
                extra=info,
            )
            if o.status == "pending":
                bucket = "pending_orders"
            elif due == 0:
                bucket = "fully_paid_orders"
            elif credit[o.id] > 0:
                bucket = "part_paid_orders"
            else:
                bucket = "unpaid_orders"
            add(bucket, o.id, o.total_amount, o.created_at, extra=info)
            if o.status in COLLECTIBLE and due > 0:
                add("collectible_balances", o.id, due, o.created_at)
        if o.status == "completed" and o.completed_at and start <= o.completed_at < end:
            row = costs.get(o.id)
            coverage[o.currency]["completed"] += 1
            if row is None:
                coverage[o.currency]["missing"] += 1
            goods, freight, other = (
                (row.goods, row.freight, row.other) if row else (None, None, None)
            )
            profit = o.total_amount - goods - freight - other if row else None
            ratio = profit * 100 / o.total_amount if row and o.total_amount else None
            for key, value in (
                ("completed_sales", o.total_amount),
                ("shipping_charged", o.shipping_total),
                ("estimated_goods_cost", estimates.get(o.id)),
                ("goods_cost", goods),
                ("freight_cost", freight),
                ("other_cost", other),
                ("gross_profit", profit),
                ("gross_margin", ratio),
            ):
                add(
                    key,
                    o.id,
                    value,
                    o.completed_at,
                    extra={
                        "costs": row.values() if row else None,
                        "sale": f"{o.total_amount:.2f}",
                    },
                )
    currencies = sorted(currencies or {"NGN"})
    report = {
        "coverage": dict(coverage),
        "period": {},
        "current": {},
        "currencies": currencies,
        "metrics": METRICS,
        "timezone": "Africa/Lagos",
        "period_start": start,
        "period_end_exclusive": end,
        "as_of": datetime.now(UTC),
    }
    for cur in currencies:
        missing["bank_settlements"].add(cur)
        if totals["completed_sales"][cur] and cur not in missing["gross_profit"]:
            missing["gross_margin"].discard(cur)
            totals["gross_margin"][cur] = (
                totals["gross_profit"][cur] * 100 / totals["completed_sales"][cur]
            )
        else:
            missing["gross_margin"].add(cur)
        if (
            totals["receipts_without_fee_data"][cur]
            and not totals["receipts_with_fee_data"][cur]
        ):
            for key in (
                "net_receipts",
                "provider_fees",
                "buyer_fees",
                "business_fees",
                "unassigned_fees",
            ):
                missing[key].add(cur)
    for key, definition in METRICS.items():
        report[definition["scope"]][key] = {
            cur: None if cur in missing[key] else f"{totals[key][cur]:.2f}"
            for cur in currencies
        }
    if metric:
        return {
            "total": count,
            "items": details,
            "offset": offset,
            "limit": 25,
            "value": report[METRICS[metric]["scope"]][metric],
        }
    return report
