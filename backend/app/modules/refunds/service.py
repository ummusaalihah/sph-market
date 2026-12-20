"""Refund decisions, fund reservations and provider outcome application."""

import secrets
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import ROUND_HALF_UP, Decimal
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import ConflictError, ResourceNotFoundError
from app.modules.audit.service import record_audit
from app.modules.notifications.service import queue_event
from app.modules.orders.models import Order
from app.modules.orders.service import fingerprint, money
from app.modules.payments.models import Payment
from app.modules.payments.provider import RefundResult
from app.modules.procurement.models import MoqCampaign
from app.modules.refunds.models import Refund, RefundTransaction
from app.modules.rollovers.models import OrderRollover

CENT = Decimal("0.01")
ACTIVE_REFUND_STATUSES = ("pending", "approved", "processing", "partially_processed")


@dataclass
class RefundAssessment:
    order: Order
    refund_type: str
    percentage: Decimal
    eligible: Decimal
    amount: Decimal
    sources: list[tuple[Payment, Decimal]]
    prior: Refund | None

    @property
    def fingerprint(self) -> str:
        return fingerprint(
            {
                "order_id": str(self.order.id),
                "refund_type": self.refund_type,
                "financial_version": self.order.financial_version,
                "order_status": self.order.status,
                "cancellation_initiator": self.order.cancellation_initiator,
                "eligible_amount": money(self.eligible),
                "refund_percentage": money(self.percentage),
                "refund_amount": money(self.amount),
                "existing_refund_id": str(self.prior.id) if self.prior else None,
            }
        )


def validated_allocations(rollover: OrderRollover) -> list[tuple[UUID, Decimal]]:
    rows = rollover.payment_allocations
    if not isinstance(rows, list):
        raise ConflictError("Rollover allocations require review")
    result: list[tuple[UUID, Decimal]] = []
    seen: set[UUID] = set()
    try:
        for row in rows:
            if not isinstance(row, dict):
                raise TypeError
            payment_id = UUID(row["payment_id"])
            amount = Decimal(row["amount"])
            allocated_at = datetime.fromisoformat(row["allocated_at"])
            if (
                payment_id in seen
                or amount <= 0
                or amount != amount.quantize(CENT)
                or allocated_at.utcoffset() is None
            ):
                raise ValueError
            seen.add(payment_id)
            result.append((payment_id, amount))
    except (ValueError, TypeError, KeyError, ArithmeticError) as exc:
        raise ConflictError("Rollover allocations require review") from exc
    if sum((amount for _, amount in result), Decimal(0)) != rollover.credit_amount:
        raise ConflictError("Rollover allocations require review")
    return result


async def lock_order(session: AsyncSession, identifier: UUID) -> Order:
    order = await session.scalar(
        select(Order)
        .where(Order.id == identifier)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if order is None:
        raise ResourceNotFoundError("Order not found")
    return order


async def available_payment_sources(
    session: AsyncSession, order_id: UUID
) -> list[tuple[Payment, Decimal]]:
    """Return original-payment provenance still allocated to this order.

    Caller locks the order first. Original payment rows are locked before any
    refund allocation or rollover changes are committed.
    """
    direct = (
        await session.scalars(
            select(Payment)
            .where(
                Payment.order_id == order_id,
                Payment.status == "successful",
                Payment.applied_amount > 0,
            )
            .order_by(Payment.paid_at, Payment.id)
            .with_for_update()
        )
    ).all()
    incoming = (
        await session.scalars(
            select(OrderRollover).where(
                OrderRollover.destination_order_id == order_id,
                OrderRollover.status == "completed",
            )
        )
    ).all()
    outgoing = (
        await session.scalars(
            select(OrderRollover).where(
                OrderRollover.source_order_id == order_id,
                OrderRollover.status == "completed",
            )
        )
    ).all()
    amounts: dict[UUID, Decimal] = {
        payment.id: payment.applied_amount for payment in direct
    }
    for rollover in incoming:
        for payment_id, amount in validated_allocations(rollover):
            amounts[payment_id] = amounts.get(payment_id, Decimal(0)) + amount
    for rollover in outgoing:
        for payment_id, amount in validated_allocations(rollover):
            amounts[payment_id] = amounts.get(payment_id, Decimal(0)) - amount
    transactions = (
        await session.scalars(
            select(RefundTransaction)
            .join(Refund, Refund.id == RefundTransaction.refund_id)
            .where(Refund.order_id == order_id, RefundTransaction.status != "failed")
        )
    ).all()
    for transaction in transactions:
        amounts[transaction.payment_id] = (
            amounts.get(transaction.payment_id, Decimal(0)) - transaction.amount
        )
    if any(amount < 0 for amount in amounts.values()):
        raise ConflictError("Financial allocations require review")
    missing = sorted(set(amounts) - {payment.id for payment in direct}, key=str)
    inherited = (
        (
            await session.scalars(
                select(Payment)
                .where(Payment.id.in_(missing))
                .order_by(Payment.id)
                .with_for_update()
            )
        ).all()
        if missing
        else []
    )
    payments = {payment.id: payment for payment in [*direct, *inherited]}
    if len(payments) != len(amounts) or any(
        payment.status != "successful" or payment.applied_amount <= 0
        for payment in payments.values()
    ):
        raise ConflictError("Original payment provenance requires review")
    return sorted(
        (
            (payments[payment_id], amount)
            for payment_id, amount in amounts.items()
            if amount > 0
        ),
        key=lambda item: (item[0].paid_at or item[0].created_at, str(item[0].id)),
    )


async def assess_refund(
    session: AsyncSession,
    order_id: UUID,
    refund_type: str,
    *,
    auto_approve: bool = False,
) -> RefundAssessment:
    order = await lock_order(session, order_id)
    if refund_type == "moq_failure":
        campaign = (
            await session.get(MoqCampaign, order.moq_campaign_id)
            if order.moq_campaign_id
            else None
        )
        if (
            order.status != "awaiting_moq_resolution"
            or campaign is None
            or campaign.status != "unsuccessful"
        ):
            raise ConflictError("Order is not awaiting failed MOQ resolution")
        percentage = Decimal(100)
    elif refund_type == "cancellation":
        if order.status != "cancelled" or order.cancellation_initiator not in {
            "customer",
            "business",
        }:
            raise ConflictError("Order does not have a classified cancellation")
        percentage = (
            Decimal(100)
            if order.cancellation_initiator == "business"
            else order.refund_percentage
        )
    elif refund_type == "other" and auto_approve:
        percentage = Decimal(100)  # Excess rollover credit is always returned in full.
    else:
        raise ConflictError("Refund type requires a defined policy")
    if await session.scalar(
        select(OrderRollover.id).where(
            OrderRollover.source_order_id == order.id,
            OrderRollover.status.in_(("pending", "accepted", "completed")),
        )
    ):
        raise ConflictError("Rollover resolution is already active")
    prior = await session.scalar(
        select(Refund)
        .where(Refund.order_id == order.id, Refund.status.in_(ACTIVE_REFUND_STATUSES))
        .order_by(Refund.created_at)
        .with_for_update()
    )
    if prior is not None:
        if prior.refund_type != refund_type:
            raise ConflictError("An active refund resolution already exists")
        return RefundAssessment(
            order,
            refund_type,
            prior.refund_percentage,
            prior.eligible_amount,
            prior.refund_amount,
            [],
            prior,
        )
    sources = await available_payment_sources(session, order.id)
    eligible = sum((amount for _, amount in sources), Decimal(0))
    amount = (eligible * percentage / 100).quantize(CENT, rounding=ROUND_HALF_UP)
    if amount <= 0 and prior is None:
        raise ConflictError("No eligible accepted payment remains")
    return RefundAssessment(
        order, refund_type, percentage, eligible, amount, sources, prior
    )


async def preview_refund(
    session: AsyncSession,
    order_id: UUID,
    refund_type: str,
) -> dict:
    assessment = await assess_refund(session, order_id, refund_type)
    return {
        "order_id": order_id,
        "order_reference": assessment.order.reference,
        "refund_type": refund_type,
        "currency": assessment.order.currency,
        "eligible_amount": money(assessment.eligible),
        "refund_percentage": money(assessment.percentage),
        "refund_amount": money(assessment.amount),
        "non_refundable_amount": money(assessment.eligible - assessment.amount),
        "existing_refund": {
            "id": assessment.prior.id,
            "status": assessment.prior.status,
        }
        if assessment.prior
        else None,
        "fingerprint": assessment.fingerprint,
    }


async def refund_for_order(
    session: AsyncSession,
    order_id: UUID,
    refund_type: str,
    reason: str,
    actor_id: UUID | None,
    *,
    auto_approve: bool = False,
    expected_fingerprint: str | None = None,
) -> Refund:
    if not reason.strip():
        raise ValueError("Refund reason is required")
    assessment = await assess_refund(
        session, order_id, refund_type, auto_approve=auto_approve
    )
    if assessment.prior is not None:
        return assessment.prior
    if (
        expected_fingerprint is not None
        and assessment.fingerprint != expected_fingerprint
    ):
        raise ConflictError("Refund values changed; preview again before requesting")
    order = assessment.order
    percentage = assessment.percentage
    eligible = assessment.eligible
    amount = assessment.amount
    sources = assessment.sources
    refund = Refund(
        order_id=order.id,
        reference="REF-" + secrets.token_hex(16).upper(),
        refund_type=refund_type,
        eligible_amount=eligible,
        refund_percentage=percentage,
        refund_amount=amount,
        policy_snapshot={
            "order_refund_percentage": money(order.refund_percentage),
            "applied_percentage": money(percentage),
            "refund_terms": order.refund_terms_snapshot,
            "cancellation_initiator": order.cancellation_initiator,
            "calculated_at": datetime.now(UTC).isoformat(),
        },
        status="approved" if auto_approve else "pending",
        reason=reason,
        requested_by=actor_id,
        approved_by=actor_id if auto_approve else None,
        approved_at=datetime.now(UTC) if auto_approve else None,
    )
    session.add(refund)
    await session.flush()
    if auto_approve:
        await allocate_refund_transactions(session, refund, sources)
    await record_audit(
        session,
        actor_type="user" if actor_id else "system",
        actor_id=actor_id,
        action="refunds.request",
        entity_type="refunds",
        entity_id=str(refund.id),
        new_values={
            "order_id": str(order.id),
            "amount": money(amount),
            "type": refund_type,
            "status": refund.status,
        },
    )
    order.financial_version += 1
    await session.commit()
    return refund


async def allocate_refund_transactions(
    session: AsyncSession, refund: Refund, sources: list[tuple[Payment, Decimal]]
) -> None:
    remaining = refund.refund_amount
    for payment, available in sources:
        if remaining <= 0:
            break
        allocated = min(remaining, available)
        session.add(
            RefundTransaction(
                refund_id=refund.id,
                payment_id=payment.id,
                reference="RFT-" + secrets.token_hex(16).upper(),
                amount=allocated,
                status="pending",
                requires_review=False,
            )
        )
        remaining -= allocated
    if remaining != 0:
        raise ConflictError("Insufficient original payment value for refund")


async def approve_refund(
    session: AsyncSession,
    refund_id: UUID,
    actor_id: UUID,
    expected_amount: Decimal | None = None,
) -> Refund:
    order_id = await session.scalar(
        select(Refund.order_id).where(Refund.id == refund_id)
    )
    if order_id is None:
        raise ResourceNotFoundError("Refund not found")
    order = await lock_order(session, order_id)
    refund = await session.scalar(
        select(Refund)
        .where(Refund.id == refund_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if refund.status == "approved":
        return refund
    if refund.status != "pending":
        raise ConflictError("Refund is not pending approval")
    if expected_amount is not None and expected_amount != refund.refund_amount:
        raise ConflictError("Refund amount changed")
    sources = await available_payment_sources(session, order.id)
    if sum((amount for _, amount in sources), Decimal(0)) < refund.refund_amount:
        raise ConflictError("Available payment value changed; request a new refund")
    await allocate_refund_transactions(session, refund, sources)
    refund.status = "approved"
    refund.approved_by = actor_id
    refund.approved_at = datetime.now(UTC)
    order.financial_version += 1
    await record_audit(
        session,
        actor_type="user",
        actor_id=actor_id,
        action="refunds.approve",
        entity_type="refunds",
        entity_id=str(refund.id),
        new_values={"amount": money(refund.refund_amount)},
    )
    await session.commit()
    return refund


async def reject_refund(
    session: AsyncSession, refund_id: UUID, actor_id: UUID, reason: str
) -> Refund:
    if not reason.strip():
        raise ValueError("Rejection reason is required")
    order_id = await session.scalar(
        select(Refund.order_id).where(Refund.id == refund_id)
    )
    if order_id is None:
        raise ResourceNotFoundError("Refund not found")
    await lock_order(session, order_id)
    refund = await session.scalar(
        select(Refund)
        .where(Refund.id == refund_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if refund.status == "rejected":
        return refund
    if refund.status != "pending":
        raise ConflictError("Only pending refunds can be rejected")
    refund.status = "rejected"
    refund.rejection_reason = reason
    await record_audit(
        session,
        actor_type="user",
        actor_id=actor_id,
        action="refunds.reject",
        entity_type="refunds",
        entity_id=str(refund.id),
        new_values={"reason": reason},
    )
    await session.commit()
    return refund


async def queue_refund(
    session: AsyncSession, refund_id: UUID, actor_id: UUID
) -> Refund:
    refund = await session.scalar(
        select(Refund)
        .where(Refund.id == refund_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if refund is None:
        raise ResourceNotFoundError("Refund not found")
    if refund.status in {"processing", "partially_processed", "successful"}:
        return refund
    if refund.status != "approved":
        raise ConflictError("Refund is not approved")
    refund.status = "processing"
    await record_audit(
        session,
        actor_type="user",
        actor_id=actor_id,
        action="refunds.process",
        entity_type="refunds",
        entity_id=str(refund.id),
        new_values={"status": refund.status},
    )
    await session.commit()
    return refund


async def apply_refund_result(
    session: AsyncSession, transaction_id: UUID, proof: RefundResult
) -> RefundTransaction:
    refund_id = await session.scalar(
        select(RefundTransaction.refund_id).where(
            RefundTransaction.id == transaction_id
        )
    )
    if refund_id is None:
        raise ResourceNotFoundError("Refund transaction not found")
    order_id = await session.scalar(
        select(Refund.order_id).where(Refund.id == refund_id)
    )
    await lock_order(session, order_id)
    refund = await session.scalar(
        select(Refund)
        .where(Refund.id == refund_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    transaction = await session.scalar(
        select(RefundTransaction)
        .where(RefundTransaction.id == transaction_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    payment = await session.scalar(
        select(Payment)
        .where(Payment.id == transaction.payment_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if transaction.status == "successful":
        return transaction
    provider_id=payment.provider_transaction_id
    if payment.combined_reference:
        provider_id=await session.scalar(select(Payment.provider_transaction_id).where(Payment.reference==payment.combined_reference))
    valid = (
        proof.reference == transaction.reference
        and proof.amount_kobo == int(transaction.amount * 100)
        and proof.currency == payment.currency
        and proof.provider_refund_id is not None
        and (
            proof.transaction_reference is None
            or proof.transaction_reference == payment.provider_reference
        )
        and (
            proof.transaction_id is None
            or proof.transaction_id == provider_id
        )
    )
    transaction.verified_at = datetime.now(UTC)
    transaction.lease_until = None
    if not valid:
        transaction.requires_review = True
        transaction.failure_reason = "provider_refund_mismatch"
    elif proof.status == "processed":
        transaction.status = "successful"
        transaction.requires_review = False
        transaction.failure_reason = None
        transaction.processed_at = datetime.now(UTC)
        transaction.provider_refund_id = proof.provider_refund_id
        transaction.next_reconcile_at = None
    elif proof.status == "failed":
        transaction.status = "failed"
        transaction.requires_review = False
        transaction.failure_reason = "provider_confirmed_failure"
        transaction.next_reconcile_at = None
    else:
        transaction.status = "processing"
        transaction.requires_review = proof.status not in {
            "pending",
            "processing",
            "unknown",
        }
        transaction.failure_reason = (
            "provider_status_requires_review" if transaction.requires_review else None
        )
        transaction.next_reconcile_at = datetime.now(UTC)
        transaction.provider_refund_id = proof.provider_refund_id
    rows = (
        await session.scalars(
            select(RefundTransaction).where(RefundTransaction.refund_id == refund.id)
        )
    ).all()
    successful_total = sum(
        (row.amount for row in rows if row.status == "successful"), Decimal(0)
    )
    if successful_total == refund.refund_amount:
        refund.status = "successful"
        refund.completed_at = datetime.now(UTC)
    elif successful_total > 0:
        refund.status = "partially_processed"
    elif all(row.status == "failed" for row in rows):
        refund.status = "failed"
    else:
        refund.status = "processing"
    await record_audit(
        session,
        actor_type="system",
        action="refunds.verify",
        entity_type="refund_transactions",
        entity_id=str(transaction.id),
        new_values={
            "status": transaction.status,
            "requires_review": transaction.requires_review,
        },
    )
    if refund.status == "successful":
        order = await session.get(Order, refund.order_id)
        if order is None:
            raise ResourceNotFoundError("Order not found")
        await queue_event(session, order, "refund_confirmed", str(refund.id))
    await session.commit()
    return transaction


async def retry_refund_transaction(
    session: AsyncSession, transaction_id: UUID, actor_id: UUID
) -> RefundTransaction:
    refund_id = await session.scalar(
        select(RefundTransaction.refund_id).where(
            RefundTransaction.id == transaction_id
        )
    )
    if refund_id is None:
        raise ResourceNotFoundError("Refund transaction not found")
    order_id = await session.scalar(
        select(Refund.order_id).where(Refund.id == refund_id)
    )
    await lock_order(session, order_id)
    refund = await session.scalar(
        select(Refund)
        .where(Refund.id == refund_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    transaction = await session.scalar(
        select(RefundTransaction)
        .where(RefundTransaction.id == transaction_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if transaction.status != "failed" or transaction.requires_review:
        raise ConflictError("Only a verified failed refund can be retried")
    active = await session.scalar(
        select(RefundTransaction).where(RefundTransaction.retry_of_id == transaction.id)
    )
    if active is not None:
        return active
    replacement = RefundTransaction(
        refund_id=refund.id,
        payment_id=transaction.payment_id,
        retry_of_id=transaction.id,
        reference="RFT-" + secrets.token_hex(16).upper(),
        amount=transaction.amount,
        status="pending",
        requires_review=False,
    )
    session.add(replacement)
    refund.status = "processing"
    await session.flush()
    await record_audit(
        session,
        actor_type="user",
        actor_id=actor_id,
        action="refunds.retry",
        entity_type="refund_transactions",
        entity_id=str(replacement.id),
        new_values={"prior_attempt_id": str(transaction.id)},
    )
    await session.commit()
    return replacement
