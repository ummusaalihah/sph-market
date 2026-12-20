from datetime import UTC, datetime
from decimal import Decimal
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import load_only

from app.modules.audit.service import record_audit
from app.modules.notifications.service import queue_event
from app.modules.orders.models import Order, OrderItem
from app.modules.payments.models import Payment, WebhookInbox
from app.modules.payments.service import required_initial_payment
from app.modules.procurement.models import (
    MoqCampaign,
    ProcurementBatch,
    ProcurementLine,
    ProcurementReceipt,
)
from app.modules.rollovers.models import OrderRollover


async def _deadline_qualified_credit(session: AsyncSession, order: Order, closes_at: datetime) -> Decimal:
    credited = await session.scalar(select(func.coalesce(func.sum(Payment.applied_amount), 0)).where(Payment.order_id == order.id, Payment.status == "successful", Payment.requires_review.is_(False), Payment.verified_at.is_not(None), Payment.paid_at.is_not(None), Payment.paid_at <= closes_at))
    incoming = (await session.scalars(select(OrderRollover).where(OrderRollover.destination_order_id == order.id, OrderRollover.status == "completed"))).all()
    for rollover in incoming:
        for allocation in rollover.payment_allocations:
            original = (await session.execute(
                select(Payment.status, Payment.verified_at, Payment.requires_review, Payment.paid_at)
                .where(Payment.id == UUID(allocation["payment_id"]))
            )).one_or_none()
            if original and original.status == "successful" and original.verified_at and not original.requires_review and original.paid_at and original.paid_at <= closes_at:
                credited += Decimal(allocation["amount"])
    return credited


async def campaign_progress(session: AsyncSession, campaign: MoqCampaign) -> dict:
    if campaign.status in {"successful", "unsuccessful", "cancelled"}:
        quantity = campaign.finalized_quantity or 0
        return {"qualified_quantity": quantity, "threshold_met": campaign.status == "successful", "finalized": True, "largest_qualified_order_units": None}
    batch = await session.get(ProcurementBatch, campaign.batch_id)
    orders = (await session.scalars(
        select(Order)
        .options(load_only(Order.id, Order.total_amount, Order.required_deposit_percentage, raiseload=True))
        .where(Order.moq_campaign_id == campaign.id, Order.status == "confirmed")
    )).all()
    quantities = []
    for order in orders:
        credited = await _deadline_qualified_credit(session, order, batch.closes_at)
        if credited >= required_initial_payment(order.total_amount, order.required_deposit_percentage):
            quantity = await session.scalar(select(func.coalesce(func.sum(OrderItem.quantity), 0)).where(OrderItem.order_id == order.id))
            quantities.append(quantity)
    total = sum(quantities)
    met = total >= campaign.min_quantity if campaign.qualification_mode == "pooled" else any(value >= campaign.min_quantity for value in quantities)
    return {"qualified_quantity": total, "threshold_met": met, "finalized": False, "largest_qualified_order_units": max(quantities, default=0)}


async def open_batch(
    session: AsyncSession, identifier: UUID, actor_id: UUID
) -> ProcurementBatch:
    batch = await session.scalar(
        select(ProcurementBatch)
        .where(ProcurementBatch.id == identifier)
        .with_for_update()
    )
    now = datetime.now(UTC)
    if batch is None or batch.status != "draft" or batch.closes_at <= now:
        raise ValueError("Batch cannot be opened")
    batch.status = "open"
    batch.opens_at = now
    batch.version += 1
    await record_audit(
        session,
        actor_type="user",
        actor_id=actor_id,
        action="batches.open",
        entity_type="procurement_batches",
        entity_id=str(identifier),
        old_values={"status": "draft"},
        new_values={"status": "open"},
    )
    await session.commit()
    return batch


async def close_batch(
    session: AsyncSession, identifier: UUID, actor_id: UUID | None
) -> ProcurementBatch:
    batch = await session.scalar(
        select(ProcurementBatch)
        .where(ProcurementBatch.id == identifier)
        .with_for_update()
    )
    now = datetime.now(UTC)
    if batch is None:
        raise ValueError("Batch does not exist")
    if batch.status == "closed":
        return batch
    if batch.status != "open" or batch.closes_at > now:
        raise ValueError("Batch is not expired and open")
    campaigns = (
        await session.scalars(
            select(MoqCampaign)
            .where(MoqCampaign.batch_id == identifier)
            .order_by(MoqCampaign.id)
            .with_for_update()
        )
    ).all()
    orders = (
        await session.scalars(
            select(Order).where(Order.batch_id == identifier)
            .order_by(Order.id).with_for_update()
            .execution_options(populate_existing=True)
        )
    ).all()
    if orders:
        order_ids = [order.id for order in orders]
        pending = await session.scalar(
            select(Payment.id).where(
                Payment.order_id.in_(order_ids),
                Payment.status == "pending",
            ).limit(1)
        )
        if pending is not None:
            raise ValueError("Pending payments must be reconciled before batch closure")
        pending_webhook = await session.scalar(select(WebhookInbox.id).join(Payment, func.coalesce(Payment.combined_reference,Payment.reference) == WebhookInbox.reference).where(Payment.order_id.in_(order_ids), WebhookInbox.status.in_(("pending", "processing", "retry"))).limit(1))
        if pending_webhook is not None:
            raise ValueError("Pending payment webhook must be reconciled before batch closure")
    eligible: set[UUID] = set()
    for order in orders:
        if order.status != "confirmed":
            continue
        credited = await _deadline_qualified_credit(session, order, batch.closes_at)
        if credited >= required_initial_payment(order.total_amount, order.required_deposit_percentage):
            eligible.add(order.id)
    items = (
        await session.scalars(
            select(OrderItem).where(OrderItem.order_id.in_([order.id for order in orders]))
            .order_by(OrderItem.id).with_for_update()
        )
    ).all() if orders else []
    item_by_order: dict[UUID, list[OrderItem]] = {}
    for item in items:
        item_by_order.setdefault(item.order_id, []).append(item)
    campaign_success: set[UUID] = set()
    for campaign in campaigns:
        if campaign.status in {"draft", "open"}:
            campaign_orders = [order for order in orders if order.id in eligible and order.moq_campaign_id == campaign.id]
            quantities = [sum(item.quantity for item in item_by_order.get(order.id, [])) for order in campaign_orders]
            quantity = sum(quantities)
            qualifies = quantity >= campaign.min_quantity if campaign.qualification_mode == "pooled" else any(value >= campaign.min_quantity for value in quantities)
            campaign.status = (
                "successful" if campaign.status == "open" and qualifies
                else "unsuccessful" if campaign.status == "open" else "cancelled"
            )
            campaign.finalized_quantity = quantity if campaign.status != "cancelled" else None
            campaign.closed_at = now
            campaign.version += 1
            await record_audit(
                session,
                actor_type="user" if actor_id else "system",
                actor_id=actor_id,
                action="moq_campaigns.close",
                entity_type="moq_campaigns",
                entity_id=str(campaign.id),
                new_values={"status": campaign.status, "finalized_quantity": campaign.finalized_quantity},
            )
        if campaign.status == "successful":
            campaign_success.add(campaign.id)
    totals: dict[tuple[UUID, UUID, UUID | None], int] = {}
    for order in orders:
        if order.moq_campaign_id and order.moq_campaign_id not in campaign_success:
            if order.status == "confirmed":
                order.status = "awaiting_moq_resolution"
                order.version += 1
                await record_audit(session, actor_type="system", action="orders.moq_failed", entity_type="orders", entity_id=str(order.id), new_values={"status": order.status})
                await queue_event(session, order, "moq_unsuccessful", str(order.id))
            continue
        if order.id not in eligible:
            continue
        order.procurement_qualified_at = now
        for item in item_by_order.get(order.id, []):
            key = item.offer_id, item.variant_id, order.moq_campaign_id
            totals[key] = totals.get(key, 0) + item.quantity
    for (offer_id, variant_id, campaign_id), quantity in totals.items():
        session.add(ProcurementLine(batch_id=identifier, campaign_id=campaign_id, offer_id=offer_id, variant_id=variant_id, quantity=quantity))
    batch.status = "closed"
    batch.closed_at = now
    batch.version += 1
    await record_audit(
        session,
        actor_type="user" if actor_id else "system",
        actor_id=actor_id,
        action="batches.close",
        entity_type="procurement_batches",
        entity_id=str(identifier),
        old_values={"status": "open"},
        new_values={"status": "closed"},
    )
    await session.commit()
    return batch


async def cancel_batch(
    session: AsyncSession, identifier: UUID, reason: str, actor_id: UUID
) -> ProcurementBatch:
    batch = await session.scalar(
        select(ProcurementBatch)
        .where(ProcurementBatch.id == identifier)
        .with_for_update()
    )
    if batch is None or batch.status not in ("draft", "open") or not reason.strip():
        raise ValueError("Batch cannot be cancelled")
    await _cancel_orders_for_procurement_failure(session, Order.batch_id == identifier, reason, actor_id)
    campaigns = (
        await session.scalars(
            select(MoqCampaign)
            .where(MoqCampaign.batch_id == identifier)
            .with_for_update()
        )
    ).all()
    for campaign in campaigns:
        if campaign.status in ("draft", "open"):
            campaign.status = "cancelled"
            campaign.version += 1
            await record_audit(
                session,
                actor_type="user",
                actor_id=actor_id,
                action="moq_campaigns.cancel",
                entity_type="moq_campaigns",
                entity_id=str(campaign.id),
                new_values={"reason": reason},
            )
    batch.status = "cancelled"
    batch.cancelled_at = datetime.now(UTC)
    batch.cancellation_reason = reason
    batch.version += 1
    await record_audit(
        session,
        actor_type="user",
        actor_id=actor_id,
        action="batches.cancel",
        entity_type="procurement_batches",
        entity_id=str(identifier),
        new_values={"reason": reason},
    )
    await session.commit()
    return batch


async def cancel_campaign(
    session: AsyncSession, identifier: UUID, reason: str, actor_id: UUID
) -> MoqCampaign:
    campaign = await session.scalar(
        select(MoqCampaign).where(MoqCampaign.id == identifier).with_for_update()
    )
    if (
        campaign is None
        or campaign.status not in ("draft", "open")
        or not reason.strip()
    ):
        raise ValueError("Campaign cannot be cancelled")
    await _cancel_orders_for_procurement_failure(session, Order.moq_campaign_id == identifier, reason, actor_id)
    campaign.status = "cancelled"
    campaign.version += 1
    await record_audit(
        session,
        actor_type="user",
        actor_id=actor_id,
        action="moq_campaigns.cancel",
        entity_type="moq_campaigns",
        entity_id=str(identifier),
        new_values={"reason": reason},
    )
    await session.commit()
    return campaign


async def _cancel_orders_for_procurement_failure(session: AsyncSession, predicate, reason: str, actor_id: UUID) -> None:
    orders = (await session.scalars(select(Order).where(predicate, Order.status.in_(("pending", "confirmed"))).order_by(Order.id).with_for_update())).all()
    if not orders:
        return
    ids = [order.id for order in orders]
    unresolved = await session.scalar(select(Payment.id).where(Payment.order_id.in_(ids), ((Payment.status == "pending") | (Payment.requires_review.is_(True)))).limit(1))
    if unresolved:
        raise ValueError("Unresolved payment attempts must be reconciled before procurement cancellation")
    now = datetime.now(UTC)
    for order in orders:
        order.status = "cancelled"
        order.cancelled_at = now
        order.cancellation_reason = reason
        order.cancellation_initiator = "business"
        order.version += 1
        order.financial_version += 1
        await record_audit(session, actor_type="user", actor_id=actor_id, action="orders.cancelled", entity_type="orders", entity_id=str(order.id), new_values={"initiator": "business", "reason": reason, "procurement_failure": True})
        await queue_event(session, order, "order_cancelled", str(order.id))


async def procure_batch(session: AsyncSession, identifier: UUID, actor_id: UUID) -> ProcurementBatch:
    batch = await session.scalar(select(ProcurementBatch).where(ProcurementBatch.id == identifier).with_for_update().execution_options(populate_existing=True))
    if batch is None or batch.status != "closed":
        raise ValueError("Only a closed batch can be procured")
    lines = (await session.scalars(select(ProcurementLine).where(ProcurementLine.batch_id == identifier).order_by(ProcurementLine.id))).all()
    if not lines:
        raise ValueError("Batch has no eligible procurement quantities")
    required: dict[UUID, int] = {}
    for line in lines:
        required[line.variant_id] = required.get(line.variant_id, 0) + line.quantity
    for variant_id, quantity in required.items():
        session.add(ProcurementReceipt(batch_id=identifier, variant_id=variant_id, required_quantity=quantity))
    orders = (await session.scalars(select(Order).where(Order.batch_id == identifier, Order.status == "confirmed").order_by(Order.id).with_for_update())).all()
    for order in orders:
        if order.procurement_qualified_at is not None:
            order.status = "procured"
            order.version += 1
            await record_audit(session, actor_type="user", actor_id=actor_id, action="orders.procured", entity_type="orders", entity_id=str(order.id), new_values={"status": "procured"})
    batch.status = "procured"
    batch.procured_at = datetime.now(UTC)
    batch.version += 1
    await record_audit(session, actor_type="user", actor_id=actor_id, action="batches.procure", entity_type="procurement_batches", entity_id=str(identifier), new_values={"status": batch.status, "line_count": len(lines)})
    await session.commit()
    return batch


async def ship_batch(session: AsyncSession, identifier: UUID, actor_id: UUID, estimated_arrival_at: datetime | None = None) -> ProcurementBatch:
    batch = await session.scalar(select(ProcurementBatch).where(ProcurementBatch.id == identifier).with_for_update().execution_options(populate_existing=True))
    if batch is None or batch.status != "procured":
        raise ValueError("Only a procured batch can be shipped")
    if estimated_arrival_at is not None and estimated_arrival_at.tzinfo is None:
        raise ValueError("Expected arrival must include a timezone")
    changed=estimated_arrival_at is not None and estimated_arrival_at!=batch.estimated_arrival_at
    if estimated_arrival_at is not None:
        if estimated_arrival_at<=batch.closes_at:
            raise ValueError("Estimated arrival must follow closing")
        batch.estimated_arrival_at = estimated_arrival_at
    orders = (await session.scalars(select(Order).where(Order.batch_id == identifier, Order.status == "procured").order_by(Order.id).with_for_update())).all()
    for order in orders:
        order.status = "in_transit"
        order.version += 1
        await record_audit(session, actor_type="user", actor_id=actor_id, action="orders.in_transit", entity_type="orders", entity_id=str(order.id), new_values={"status": order.status})
    batch.status = "in_transit"
    batch.shipped_at = datetime.now(UTC)
    batch.version += 1
    if changed:
        from app.modules.procurement.planning import schedule_notifications
        await schedule_notifications(session,batch)
    await record_audit(session, actor_type="user", actor_id=actor_id, action="batches.ship", entity_type="procurement_batches", entity_id=str(identifier), new_values={"status": batch.status, "estimated_arrival_at": batch.estimated_arrival_at.isoformat() if batch.estimated_arrival_at else None})
    await session.commit()
    return batch


async def record_arrival(session: AsyncSession, identifier: UUID, cumulative: dict[UUID, int], actor_id: UUID) -> ProcurementBatch:
    batch = await session.scalar(select(ProcurementBatch).where(ProcurementBatch.id == identifier).with_for_update().execution_options(populate_existing=True))
    if batch is None or batch.status not in {"in_transit", "arrived"}:
        raise ValueError("Batch is not in transit")
    receipts = (await session.scalars(select(ProcurementReceipt).where(ProcurementReceipt.batch_id == identifier).order_by(ProcurementReceipt.variant_id).with_for_update().execution_options(populate_existing=True))).all()
    by_variant = {row.variant_id: row for row in receipts}
    if not cumulative or not set(cumulative) <= set(by_variant):
        raise ValueError("Arrival must name procured variants")
    for variant_id, quantity in cumulative.items():
        receipt = by_variant[variant_id]
        if quantity < receipt.received_quantity or quantity > receipt.required_quantity:
            raise ValueError("Cumulative receipt is outside purchased quantity")
        if quantity != receipt.received_quantity:
            before = receipt.received_quantity
            receipt.received_quantity = quantity
            await record_audit(session, actor_type="user", actor_id=actor_id, action="procurement.receive", entity_type="procurement_receipts", entity_id=str(receipt.id), old_values={"received_quantity": before}, new_values={"received_quantity": quantity, "difference": quantity - before, "required_quantity": receipt.required_quantity})
    complete = all(row.received_quantity == row.required_quantity for row in receipts)
    for receipt in receipts:
        receipt.requires_review = not complete and receipt.received_quantity < receipt.required_quantity
    if complete and batch.status != "arrived":
        batch.status = "arrived"
        batch.arrived_at = datetime.now(UTC)
        batch.version += 1
        await record_audit(session, actor_type="user", actor_id=actor_id, action="batches.arrive", entity_type="procurement_batches", entity_id=str(identifier), new_values={"status": batch.status})
    await session.commit()
    return batch
