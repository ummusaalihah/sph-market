from datetime import UTC, datetime, timedelta
from decimal import Decimal

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import ProviderUnavailableError
from app.core.logging import unexpected_context
from app.modules.audit.service import record_audit
from app.modules.orders.models import Order
from app.modules.payments.models import Payment, WebhookInbox
from app.modules.payments.provider import PaymentProvider
from app.modules.payments.service import apply_verified_result
from app.modules.procurement.models import ProcurementBatch
from app.modules.refunds.models import RefundTransaction
from app.modules.refunds.service import apply_refund_result


async def _flag_expired_unresolved(session: AsyncSession, payment: Payment) -> None:
    if payment.reconcile_attempts < 5 or payment.requires_review:
        return
    if payment.status != "pending":
        return
    members = (
        Payment.combined_reference == payment.reference
        if payment.combined_reference
        else Payment.id == payment.id
    )
    rows = (
        await session.execute(
            select(Payment, Order, ProcurementBatch.closes_at)
            .join(Order, Order.id == Payment.order_id)
            .outerjoin(ProcurementBatch, ProcurementBatch.id == Order.batch_id)
            .where(members)
            .order_by(Payment.order_id)
            .with_for_update(of=Payment)
        )
    ).all()
    now = datetime.now(UTC)
    if any(close and close <= now for _, _, close in rows):
        reason = "unresolved_at_batch_deadline"
    elif any(o.status == "pending" and o.quote_expires_at <= now for _, o, _ in rows):
        reason = "unresolved_at_payment_deadline"
    else:
        return
    for member, _, _ in rows:
        member.requires_review = True
        member.reconciliation_reason = reason
        await record_audit(
            session,
            actor_type="system",
            action="payments.reconciliation_review",
            entity_type="payments",
            entity_id=str(member.id),
            new_values={
                "requires_review": True,
                "reason": member.reconciliation_reason,
            },
        )


async def _finish(
    session: AsyncSession,
    identifier,
    status: str,
    error_code: str | None = None,
    proof=None,
) -> None:
    entry = await session.scalar(
        select(WebhookInbox)
        .where(WebhookInbox.id == identifier)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if entry is None:
        await session.rollback()
        return
    entry.status = status
    entry.error_code = error_code
    entry.lease_until = None
    if status == "retry":
        entry.next_attempt_at = datetime.now(UTC) + timedelta(
            seconds=min(3600, 2 ** min(entry.attempts, 10))
        )
    else:
        entry.next_attempt_at = None
        entry.processed_at = datetime.now(UTC)
    if proof is not None and proof.status == "success":
        if isinstance(proof.amount_kobo, int) and proof.amount_kobo >= 0:
            entry.actual_received_amount = Decimal(proof.amount_kobo) / 100
        entry.actual_received_currency = proof.currency
        entry.provider_transaction_id = proof.transaction_id
    await session.commit()


async def process_webhook_work(session: AsyncSession, provider: PaymentProvider) -> int:
    now = datetime.now(UTC)
    entry = await session.scalar(
        select(WebhookInbox)
        .where(
            or_(
                WebhookInbox.status == "pending",
                (WebhookInbox.status == "retry")
                & (WebhookInbox.next_attempt_at <= now),
                (WebhookInbox.status == "processing")
                & (WebhookInbox.lease_until <= now),
            )
        )
        .order_by(WebhookInbox.created_at, WebhookInbox.id)
        .limit(1)
        .with_for_update(skip_locked=True)
    )
    if entry is None:
        await session.rollback()
        return 0
    identifier, reference, event_type = entry.id, entry.reference, entry.event_type
    entry.status = "processing"
    entry.attempts += 1
    entry.lease_until = now + timedelta(minutes=2)
    await session.commit()
    if event_type.startswith("refund.") and reference:
        transaction_id = await session.scalar(
            select(RefundTransaction.id).where(RefundTransaction.reference == reference)
        )
        if transaction_id is None:
            await _finish(session, identifier, "review", "unknown_refund_reference")
            return 1
        await session.commit()  # Release the lookup connection before verification.
        try:
            proof = await provider.verify_refund(reference)
        except ProviderUnavailableError as exc:
            session.info["worker_error"] = unexpected_context(None, exc)
            await _finish(session, identifier, "retry", "provider_unavailable")
            return 1
        if proof.status == "unknown":
            await _finish(session, identifier, "retry", "refund_verification_pending")
            return 1
        transaction = await apply_refund_result(session, transaction_id, proof)
        await _finish(
            session,
            identifier,
            "review" if transaction.requires_review else "processed",
            transaction.failure_reason if transaction.requires_review else None,
        )
        return 1
    if event_type != "charge.success" or not reference:
        await _finish(session, identifier, "review", "unsupported_event")
        return 1
    try:
        proof = await provider.verify(reference)
    except ProviderUnavailableError as exc:
        session.info["worker_error"] = unexpected_context(None, exc)
        await _finish(session, identifier, "retry", "provider_unavailable")
        return 1
    if proof.status in {"pending", "unknown"}:
        await _finish(session, identifier, "retry", "verification_pending")
        return 1
    if proof.status != "success":
        await _finish(session, identifier, "review", "webhook_status_mismatch", proof)
        return 1
    payment_id = await session.scalar(
        select(Payment.id).where(Payment.reference == reference)
    )
    if payment_id is None:
        await _finish(session, identifier, "review", "unknown_payment_reference", proof)
        return 1
    payment = await apply_verified_result(
        session, payment_id, proof, provider_name=provider.name
    )
    await _finish(
        session,
        identifier,
        "review" if payment.requires_review else "processed",
        payment.reconciliation_reason if payment.requires_review else None,
        proof,
    )
    return 1


async def reconcile_pending_payment(
    session: AsyncSession, provider: PaymentProvider
) -> int:
    now = datetime.now(UTC)
    payment = await session.scalar(
        select(Payment)
        .where(
            Payment.status == "pending",
            or_(
                Payment.combined_reference.is_(None),
                Payment.combined_reference == Payment.reference,
            ),
            or_(Payment.next_reconcile_at.is_(None), Payment.next_reconcile_at <= now),
            or_(
                Payment.reconcile_lease_until.is_(None),
                Payment.reconcile_lease_until <= now,
            ),
        )
        .order_by(Payment.created_at, Payment.id)
        .limit(1)
        .with_for_update(skip_locked=True)
    )
    if payment is None:
        await session.rollback()
        return 0
    payment_id, reference = payment.id, payment.reference
    payment.reconcile_lease_until = now + timedelta(minutes=2)
    payment.reconcile_attempts += 1
    attempts = payment.reconcile_attempts
    await session.commit()
    try:
        proof = await provider.verify(reference)
    except ProviderUnavailableError as exc:
        session.info["worker_error"] = unexpected_context(None, exc)
        payment = await session.scalar(
            select(Payment)
            .where(Payment.id == payment_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        if payment is None:
            await session.rollback()
            return 1
        payment.reconcile_lease_until = None
        payment.next_reconcile_at = datetime.now(UTC) + timedelta(
            seconds=min(3600, 2 ** min(attempts, 10))
        )
        await _flag_expired_unresolved(session, payment)
        await session.commit()
        return 1
    payment = await apply_verified_result(
        session, payment_id, proof, provider_name=provider.name
    )
    payment = await session.scalar(
        select(Payment)
        .where(Payment.id == payment_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if payment is None:
        await session.rollback()
        return 1
    payment.reconcile_lease_until = None
    payment.next_reconcile_at = (
        datetime.now(UTC) + timedelta(seconds=60)
        if payment.status == "pending"
        else None
    )
    if payment.status == "pending":
        await _flag_expired_unresolved(session, payment)
    await session.commit()
    return 1
