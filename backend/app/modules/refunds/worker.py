"""Durable refund execution and reconciliation without network calls under locks."""

from datetime import UTC, datetime, timedelta

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import ProviderUnavailableError
from app.core.logging import unexpected_context
from app.modules.payments.models import Payment
from app.modules.payments.provider import PaymentProvider
from app.modules.refunds.models import Refund, RefundTransaction
from app.modules.refunds.service import apply_refund_result


async def process_refund_work(session: AsyncSession, provider: PaymentProvider) -> int:
    now = datetime.now(UTC)
    transaction = await session.scalar(
        select(RefundTransaction)
        .join(Refund, Refund.id == RefundTransaction.refund_id)
        .where(
            Refund.status.in_(("processing", "partially_processed")),
            RefundTransaction.status.in_(("pending", "processing")),
            or_(
                RefundTransaction.next_reconcile_at.is_(None),
                RefundTransaction.next_reconcile_at <= now,
            ),
            or_(
                RefundTransaction.lease_until.is_(None),
                RefundTransaction.lease_until <= now,
            ),
        )
        .order_by(RefundTransaction.created_at, RefundTransaction.id)
        .limit(1)
        .with_for_update(skip_locked=True)
    )
    if transaction is None:
        await session.rollback()
        return 0
    transaction_id, reference, amount = (
        transaction.id,
        transaction.reference,
        transaction.amount,
    )
    initiate = transaction.status == "pending"
    transaction.status = "processing"
    transaction.lease_until = now + timedelta(minutes=2)
    transaction.reconcile_attempts += 1
    attempts = transaction.reconcile_attempts
    payment = await session.get(Payment, transaction.payment_id)
    payment_reference = payment.provider_reference
    await session.commit()
    try:
        if initiate:
            await provider.initiate_refund(
                reference, payment_reference, int(amount * 100)
            )
            proof = await provider.verify_refund(reference)
        else:
            proof = await provider.verify_refund(reference)
    except ProviderUnavailableError as exc:
        session.info["worker_error"] = unexpected_context(None, exc)
        row = await session.scalar(
            select(RefundTransaction)
            .where(RefundTransaction.id == transaction_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        row.status = "processing"
        row.requires_review = True
        row.failure_reason = "provider_unavailable_or_uncertain"
        row.lease_until = None
        row.next_reconcile_at = datetime.now(UTC) + timedelta(
            seconds=min(3600, 2 ** min(attempts, 10))
        )
        await session.commit()
        return 1
    await apply_refund_result(session, transaction_id, proof)
    if proof.status in {"pending", "processing", "unknown"}:
        row = await session.scalar(
            select(RefundTransaction)
            .where(RefundTransaction.id == transaction_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        row.next_reconcile_at = datetime.now(UTC) + timedelta(
            seconds=min(3600, 2 ** min(attempts, 10))
        )
        await session.commit()
    return 1
