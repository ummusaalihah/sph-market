"""Customer-consented replacement orders with original payment provenance."""

import secrets
from datetime import UTC, datetime
from decimal import Decimal
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import ConflictError, ResourceNotFoundError
from app.modules.audit.service import record_audit
from app.modules.customers.schemas import normalize_phone
from app.modules.notifications.service import queue_event
from app.modules.offers.models import PurchaseOffer
from app.modules.orders.models import Order, OrderItem
from app.modules.orders.schemas import CheckoutItem, QuoteRequest
from app.modules.orders.service import calculate_groups, fingerprint, money
from app.modules.procurement.models import MoqCampaign, ProcurementBatch
from app.modules.refunds.models import Refund, RefundTransaction
from app.modules.refunds.service import (
    ACTIVE_REFUND_STATUSES,
    available_payment_sources,
    lock_order,
)
from app.modules.rollovers.models import OrderRollover


async def _current_offer(
    session: AsyncSession,
    campaign_id: UUID,
    offer_lines: list[dict],
    fulfilment_method: str,
    *,
    lock: bool = False,
) -> dict:
    groups = await calculate_groups(
        session,
        QuoteRequest(
            items=[CheckoutItem.model_validate(line) for line in offer_lines],
            fulfilment_method=fulfilment_method,
        ),
        lock=lock,
    )
    if (
        len(groups) != 1
        or groups[0]["purchase_type"] != "moq"
        or groups[0]["moq_campaign_id"] != str(campaign_id)
    ):
        raise ConflictError("Destination offers must belong to one open MOQ campaign")
    return groups[0]


async def _source_terms(session: AsyncSession, order: Order) -> dict:
    rows = (
        await session.scalars(
            select(OrderItem)
            .where(OrderItem.order_id == order.id)
            .order_by(OrderItem.id)
        )
    ).all()
    return {
        "order_reference": order.reference,
        "purchase_type": order.purchase_type,
        "total_amount": money(order.total_amount),
        "deposit_percentage": money(order.required_deposit_percentage),
        "refund_percentage": money(order.refund_percentage),
        "refund_terms": order.refund_terms_snapshot,
        "fulfilment_method": order.fulfilment_method,
        "items": [
            {
                "offer_id": str(item.offer_id),
                "quantity": item.quantity,
                "unit_price": money(item.unit_price),
                "unit_shipping_fee": money(item.unit_shipping_fee),
                "sku": item.sku,
            }
            for item in rows
        ],
    }


async def _financial_snapshot(
    session: AsyncSession, source: Order, group: dict, expires_at: datetime
) -> dict:
    sources = await available_payment_sources(session, source.id)
    available = sum((amount for _, amount in sources), Decimal(0))
    proposed = Decimal(group["total_amount"])
    transfer = min(available, proposed)
    offer_ids = sorted((UUID(item["offer_id"]) for item in group["items"]), key=str)
    offer_rows = (
        await session.scalars(select(PurchaseOffer).where(PurchaseOffer.id.in_(offer_ids)))
    ).all()
    if len(offer_rows) != len(offer_ids):
        raise ConflictError("Destination offers changed")
    pricing_revision = fingerprint(
        [
            source.financial_version,
            sorted(
                (str(offer.id), offer.price_updated_at.isoformat())
                for offer in offer_rows
            ),
        ]
    )
    return {
        "original_order_value": money(source.total_amount),
        "proposed_order_value": money(proposed),
        "eligible_transferred_payment": money(transfer),
        "outstanding_balance": money(proposed - transfer),
        "excess_refundable_amount": money(available - transfer),
        "currency": source.currency,
        "pricing_revision": pricing_revision,
        "expires_at": expires_at.isoformat(),
    }


async def _validate_financial_snapshot(
    session: AsyncSession, source: Order, rollover: OrderRollover, group: dict
) -> None:
    expected = rollover.offered_terms_snapshot.get("financial_snapshot")
    if expected is None or expected != await _financial_snapshot(
        session, source, group, rollover.expires_at
    ):
        raise ConflictError("Rollover financial terms changed; request a new proposal")


async def propose_rollover(
    session: AsyncSession,
    source_id: UUID,
    campaign_id: UUID,
    offer_lines: list[dict],
    expires_at: datetime,
    actor_id: UUID,
) -> OrderRollover:
    source = await lock_order(session, source_id)
    now = datetime.now(UTC)
    if source.status != "awaiting_moq_resolution" or source.moq_campaign_id is None:
        raise ConflictError("Order is not eligible for MOQ rollover")
    failed_campaign = await session.get(MoqCampaign, source.moq_campaign_id)
    if failed_campaign is None or failed_campaign.status != "unsuccessful":
        raise ConflictError("Source MOQ campaign has not failed")
    if expires_at <= now:
        raise ConflictError("Proposal must expire in the future")
    active = await session.scalar(
        select(OrderRollover)
        .where(
            OrderRollover.source_order_id == source.id,
            OrderRollover.status.in_(("pending", "accepted", "completed")),
        )
        .with_for_update()
    )
    if active:
        raise ConflictError("An active rollover already exists")
    if await session.scalar(
        select(Refund.id).where(
            Refund.order_id == source.id,
            Refund.status.in_((*ACTIVE_REFUND_STATUSES, "successful")),
        )
    ):
        raise ConflictError("Refund resolution is already active")
    group = await _current_offer(
        session, campaign_id, offer_lines, source.fulfilment_method
    )
    batch = await session.get(ProcurementBatch, UUID(group["batch_id"]))
    if expires_at > batch.closes_at:
        raise ConflictError("Proposal expiry exceeds destination batch deadline")
    previous = await _source_terms(session, source)
    offered = {
        "group": group,
        "offer_lines": offer_lines,
        "customer_id": str(source.customer_id),
        "financial_snapshot": await _financial_snapshot(session, source, group, expires_at),
    }
    signature = fingerprint([str(source.id), previous, offered, expires_at.isoformat()])
    rollover = OrderRollover(
        source_order_id=source.id,
        destination_campaign_id=campaign_id,
        previous_total_amount=source.total_amount,
        previous_terms_snapshot=previous,
        offered_total_amount=Decimal(group["total_amount"]),
        offered_terms_snapshot=offered,
        credit_amount=Decimal(0),
        payment_allocations=[],
        proposal_fingerprint=signature,
        status="pending",
        expires_at=expires_at,
    )
    session.add(rollover)
    await session.flush()
    await record_audit(
        session,
        actor_type="user",
        actor_id=actor_id,
        action="rollovers.propose",
        entity_type="order_rollovers",
        entity_id=str(rollover.id),
        new_values={
            "source_order_id": str(source.id),
            "destination_campaign_id": str(campaign_id),
            "fingerprint": signature,
        },
    )
    await session.commit()
    return rollover


async def guest_rollover(
    session: AsyncSession,
    rollover_id: UUID,
    source_reference: str,
    phone: str,
    action: str,
    fingerprint_value: str | None = None,
) -> OrderRollover:
    try:
        phone = normalize_phone(phone)
    except ValueError as exc:
        raise ResourceNotFoundError("Rollover not found") from exc
    source_id = await session.scalar(
        select(OrderRollover.source_order_id).where(OrderRollover.id == rollover_id)
    )
    if source_id is None:
        raise ResourceNotFoundError("Rollover not found")
    source = await lock_order(session, source_id)
    rollover = await session.scalar(
        select(OrderRollover)
        .where(OrderRollover.id == rollover_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if rollover is None:
        raise ResourceNotFoundError("Rollover not found")
    if source.reference != source_reference.upper() or source.customer_phone != phone:
        raise ResourceNotFoundError("Rollover not found")
    if action == "lookup":
        return rollover
    if rollover.status == action:
        return rollover
    if rollover.status != "pending" or rollover.expires_at <= datetime.now(UTC):
        raise ConflictError("Rollover proposal is no longer available")
    if action == "accepted":
        if fingerprint_value != rollover.proposal_fingerprint:
            raise ConflictError("Rollover terms changed")
        group = await _current_offer(
            session,
            rollover.destination_campaign_id,
            rollover.offered_terms_snapshot["offer_lines"],
            source.fulfilment_method,
        )
        if group != rollover.offered_terms_snapshot["group"]:
            raise ConflictError("Destination purchase terms changed")
        await _validate_financial_snapshot(session, source, rollover, group)
        rollover.status = "accepted"
        rollover.accepted_at = datetime.now(UTC)
    elif action == "declined":
        rollover.status = "declined"
    else:
        raise ValueError("Invalid rollover action")
    await record_audit(
        session,
        actor_type="customer",
        customer_actor_id=source.customer_id,
        action="rollovers." + action,
        entity_type="order_rollovers",
        entity_id=str(rollover.id),
        new_values={
            "fingerprint": rollover.proposal_fingerprint,
            "status": rollover.status,
        },
    )
    await session.commit()
    return rollover


async def lookup_rollover(
    session: AsyncSession, source_reference: str, phone: str
) -> OrderRollover:
    try:
        phone = normalize_phone(phone)
    except ValueError as exc:
        raise ResourceNotFoundError("Rollover not found") from exc
    row = await session.scalar(
        select(OrderRollover)
        .join(Order, Order.id == OrderRollover.source_order_id)
        .where(
            Order.reference == source_reference.upper(),
            Order.customer_phone == phone,
            OrderRollover.status.in_(("pending", "accepted")),
        )
        .order_by(OrderRollover.created_at.desc())
    )
    if row is None:
        raise ResourceNotFoundError("Rollover not found")
    if row.status == "pending" and row.offered_terms_snapshot.get("financial_snapshot"):
        if row.expires_at <= datetime.now(UTC):
            raise ConflictError("Rollover proposal is no longer available")
        source = await lock_order(session, row.source_order_id)
        group = await _current_offer(
            session, row.destination_campaign_id,
            row.offered_terms_snapshot["offer_lines"], source.fulfilment_method,
        )
        if group != row.offered_terms_snapshot["group"]:
            raise ConflictError("Destination purchase terms changed")
        await _validate_financial_snapshot(session, source, row, group)
    return row


async def complete_rollover(
    session: AsyncSession, rollover_id: UUID, actor_id: UUID
) -> OrderRollover:
    source_id = await session.scalar(
        select(OrderRollover.source_order_id).where(OrderRollover.id == rollover_id)
    )
    if source_id is None:
        raise ResourceNotFoundError("Rollover not found")
    source = await lock_order(session, source_id)
    rollover = await session.scalar(
        select(OrderRollover)
        .where(OrderRollover.id == rollover_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if rollover.status == "completed":
        return rollover
    if (
        rollover.status != "accepted"
        or rollover.accepted_at is None
        or rollover.expires_at <= datetime.now(UTC)
        or source.status != "awaiting_moq_resolution"
    ):
        raise ConflictError("Rollover is not eligible for completion")
    if await session.scalar(
        select(Refund.id).where(
            Refund.order_id == source.id, Refund.status.in_(ACTIVE_REFUND_STATUSES)
        )
    ):
        raise ConflictError("Refund resolution is already active")
    group = await _current_offer(
        session,
        rollover.destination_campaign_id,
        rollover.offered_terms_snapshot["offer_lines"],
        source.fulfilment_method,
        lock=True,
    )
    if (
        group != rollover.offered_terms_snapshot["group"]
        or Decimal(group["total_amount"]) != rollover.offered_total_amount
    ):
        raise ConflictError("Destination purchase terms changed")
    await _validate_financial_snapshot(session, source, rollover, group)
    batch = await session.get(ProcurementBatch, UUID(group["batch_id"]))
    sources = await available_payment_sources(session, source.id)
    available = sum((amount for _, amount in sources), Decimal(0))
    credit = min(available, rollover.offered_total_amount)
    excess = available - credit
    remaining_credit = credit
    remaining_excess = excess
    allocations: list[dict] = []
    excess_allocations: list[tuple] = []
    now = datetime.now(UTC)
    for payment, amount in sources:
        transfer = min(amount, remaining_credit)
        if transfer:
            allocations.append(
                {
                    "payment_id": str(payment.id),
                    "amount": money(transfer),
                    "allocated_at": now.isoformat(),
                }
            )
            remaining_credit -= transfer
        extra = min(amount - transfer, remaining_excess)
        if extra:
            excess_allocations.append((payment, extra))
            remaining_excess -= extra
    if remaining_credit or remaining_excess:
        raise ConflictError("Financial allocation is incomplete")
    destination = Order(
        reference=secrets.token_hex(16).upper(),
        customer_id=source.customer_id,
        batch_id=batch.id,
        moq_campaign_id=rollover.destination_campaign_id,
        purchase_type="moq",
        source=source.source,
        status="confirmed"
        if credit >= Decimal(group["required_initial_payment"])
        else "pending",
        fulfilment_method=source.fulfilment_method,
        currency=source.currency,
        subtotal=Decimal(group["subtotal"]),
        shipping_total=Decimal(group["shipping_total"]),
        total_amount=Decimal(group["total_amount"]),
        required_deposit_percentage=Decimal(group["deposit_percentage"]),
        refund_percentage=Decimal(group["refund_percentage"]),
        refund_terms_snapshot=source.refund_terms_snapshot,
        customer_name=source.customer_name,
        customer_phone=source.customer_phone,
        customer_email=source.customer_email,
        idempotency_key=fingerprint([str(rollover.id), "replacement"]),
        idempotency_scope="rollover",
        request_fingerprint=rollover.proposal_fingerprint,
        quote_expires_at=batch.closes_at,
        confirmed_at=now
        if credit >= Decimal(group["required_initial_payment"])
        else None,
        created_by=actor_id,
    )
    session.add(destination)
    await session.flush()
    for line in group["items"]:
        session.add(
            OrderItem(
                order_id=destination.id,
                variant_id=UUID(line["variant_id"]),
                offer_id=UUID(line["offer_id"]),
                product_name=line["product_name"],
                variant_name=line["variant_name"],
                variant_attributes=line["variant_attributes"],
                sku=line["sku"],
                quantity=line["quantity"],
                unit_price=Decimal(line["unit_price"]),
                unit_shipping_fee=Decimal(line["unit_shipping_fee"]),
                exchange_rate_id=UUID(line["exchange_rate_id"])
                if line["exchange_rate_id"]
                else None,
                estimated_unit_cost=Decimal(line["estimated_unit_cost"])
                if line["estimated_unit_cost"]
                else None,
                reservation_status="not_required",
            )
        )
    rollover.destination_order_id = destination.id
    rollover.credit_amount = credit
    rollover.payment_allocations = allocations
    rollover.status = "completed"
    rollover.completed_at = now
    source.status = "rolled_over"
    source.financial_version += 1
    if excess:
        refund = Refund(
            order_id=source.id,
            reference="REF-" + secrets.token_hex(16).upper(),
            refund_type="other",
            eligible_amount=excess,
            refund_percentage=Decimal(100),
            refund_amount=excess,
            policy_snapshot={
                "policy": "excess_rollover_credit",
                "rollover_id": str(rollover.id),
                "applied_percentage": "100.00",
            },
            status="processing",
            reason="Excess rollover credit",
            requested_by=actor_id,
            approved_by=actor_id,
            approved_at=now,
        )
        session.add(refund)
        await session.flush()
        for payment, amount in excess_allocations:
            session.add(
                RefundTransaction(
                    refund_id=refund.id,
                    payment_id=payment.id,
                    reference="RFT-" + secrets.token_hex(16).upper(),
                    amount=amount,
                    status="pending",
                    requires_review=False,
                )
            )
        await record_audit(
            session,
            actor_type="user",
            actor_id=actor_id,
            action="refunds.excess_rollover",
            entity_type="refunds",
            entity_id=str(refund.id),
            new_values={"amount": money(excess), "rollover_id": str(rollover.id)},
        )
    await record_audit(
        session,
        actor_type="user",
        actor_id=actor_id,
        action="rollovers.complete",
        entity_type="order_rollovers",
        entity_id=str(rollover.id),
        new_values={
            "destination_order_id": str(destination.id),
            "credit_amount": money(credit),
            "excess_refund_amount": money(excess),
        },
    )
    await queue_event(session, destination, "moq_rollover_confirmed", str(rollover.id))
    await session.commit()
    return rollover


async def cancel_rollover(
    session: AsyncSession, rollover_id: UUID, reason: str, actor_id: UUID
) -> OrderRollover:
    if not reason.strip():
        raise ValueError("Cancellation reason is required")
    rollover = await session.scalar(
        select(OrderRollover)
        .where(OrderRollover.id == rollover_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if rollover is None:
        raise ResourceNotFoundError("Rollover not found")
    if rollover.status == "cancelled":
        return rollover
    if rollover.status not in {"pending", "accepted"}:
        raise ConflictError("Rollover cannot be cancelled")
    rollover.status = "cancelled"
    rollover.cancellation_reason = reason
    await record_audit(
        session,
        actor_type="user",
        actor_id=actor_id,
        action="rollovers.cancel",
        entity_type="order_rollovers",
        entity_id=str(rollover.id),
        new_values={"reason": reason},
    )
    await session.commit()
    return rollover
