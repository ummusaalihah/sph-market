import secrets
from datetime import UTC, datetime
from decimal import ROUND_CEILING, Decimal
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import (
    ConflictError,
    ProviderUnavailableError,
    ResourceNotFoundError,
)
from app.modules.audit.service import record_audit
from app.modules.customers.schemas import normalize_phone
from app.modules.notifications.service import queue_event
from app.modules.orders.models import Order, OrderItem
from app.modules.orders.service import fingerprint, money
from app.modules.payments.models import Payment, PaymentInitialization
from app.modules.payments.provider import (
    MockPaymentProvider,
    PaymentProvider,
    VerificationResult,
)
from app.modules.procurement.models import MoqCampaign, ProcurementBatch
from app.modules.refunds.models import Refund, RefundTransaction
from app.modules.rollovers.models import OrderRollover

CENT = Decimal("0.01")


async def set_mock_outcome(
    session: AsyncSession,
    provider: MockPaymentProvider,
    order_reference: str,
    phone: str,
    payment_reference: str,
    outcome: str,
) -> dict:
    try:
        phone = normalize_phone(phone)
    except ValueError as exc:
        raise ResourceNotFoundError("Order not found") from exc
    payment = await session.scalar(
        select(Payment)
        .join(Order, Order.id == Payment.order_id)
        .where(
            Order.reference == order_reference.upper(),
            Order.customer_phone == phone,
            Payment.reference == payment_reference,
            Payment.provider == "mock",
            Payment.status == "pending",
        )
    )
    if payment is None:
        raise ResourceNotFoundError("Order not found")
    proof = VerificationResult(
        reference=payment.reference,
        status="success" if outcome == "successful" else outcome,
        amount_kobo=amount_to_kobo(payment.amount) if outcome == "successful" else None,
        currency=payment.currency,
        transaction_id=f"mock-{payment.reference}" if outcome == "successful" else None,
        paid_at=datetime.now(UTC) if outcome == "successful" else None,
    )
    provider.set_verification(payment.reference, proof)
    return {"payment_reference": payment.reference, "outcome": outcome}


def amount_to_kobo(amount: Decimal) -> int:
    if not isinstance(amount, Decimal) or not amount.is_finite() or amount <= 0 or amount != amount.quantize(CENT):
        raise ValueError("Payment amount must be a positive whole number of kobo")
    return int(amount * 100)


def required_initial_payment(total: Decimal, percentage: Decimal) -> Decimal:
    if not total.is_finite() or total <= 0 or not percentage.is_finite() or not 0 < percentage <= 100:
        raise ValueError("Invalid payment terms")
    return (total * percentage / 100).quantize(CENT, rounding=ROUND_CEILING)


def outstanding_balance(total: Decimal, credited: Decimal) -> Decimal:
    if not total.is_finite() or not credited.is_finite() or total < 0 or credited < 0 or credited > total:
        raise ValueError("Invalid payment balance")
    return (total - credited).quantize(CENT)


def validate_payment_amount(*, purchase_type: str, total: Decimal, credited: Decimal, proposed: Decimal, deposit_percentage: Decimal) -> Decimal:
    amount_to_kobo(proposed)
    balance = outstanding_balance(total, credited)
    if proposed > balance:
        raise ValueError("Payment exceeds outstanding balance")
    minimum = required_initial_payment(total, deposit_percentage)
    if credited < minimum and proposed < minimum - credited:
        raise ValueError("Initial payment does not satisfy order terms")
    if credited == 0 and purchase_type == "in_stock" and proposed != total:
        raise ValueError("Initial payment does not satisfy order terms")
    if credited > 0 and purchase_type == "in_stock":
        raise ValueError("Stock orders do not allow installments")
    return proposed


async def credited_amount(session: AsyncSession, order_id: UUID) -> Decimal:
    direct = await session.scalar(select(func.coalesce(func.sum(Payment.applied_amount), 0)).where(Payment.order_id == order_id))
    incoming = (await session.scalars(select(OrderRollover).where(OrderRollover.destination_order_id == order_id, OrderRollover.status == "completed"))).all()
    outgoing = (await session.scalars(select(OrderRollover).where(OrderRollover.source_order_id == order_id, OrderRollover.status == "completed"))).all()
    refunded = await session.scalar(select(func.coalesce(func.sum(RefundTransaction.amount), 0)).join(Refund, Refund.id == RefundTransaction.refund_id).where(Refund.order_id == order_id, RefundTransaction.status == "successful"))
    direct_amount = direct if direct is not None else Decimal(0)
    refunded_amount = refunded if refunded is not None else Decimal(0)
    return direct_amount + sum((row.credit_amount for row in incoming), Decimal(0)) - sum((row.credit_amount for row in outgoing), Decimal(0)) - refunded_amount


def _initialization_output(payment: Payment, record: PaymentInitialization) -> dict:
    return {"payment_reference": payment.reference, "amount": money(payment.amount), "currency": payment.currency, "status": payment.status, "authorization_url": record.authorization_url}


async def _lock_initialization(session: AsyncSession, initialization_id: UUID) -> PaymentInitialization:
    record = await session.scalar(select(PaymentInitialization).where(PaymentInitialization.id == initialization_id).with_for_update().execution_options(populate_existing=True))
    if record is None:
        raise ResourceNotFoundError("Payment initialization not found")
    return record


async def initialize_payment(session: AsyncSession, order_reference: str, phone: str, amount: Decimal, idempotency_key: str, provider: PaymentProvider) -> dict:
    if not 8 <= len(idempotency_key) <= 100 or not idempotency_key.replace("-", "").replace("_", "").isalnum():
        raise ValueError("Invalid idempotency key")
    try:
        phone = normalize_phone(phone)
    except ValueError as exc:
        raise ResourceNotFoundError("Order not found") from exc
    order = await session.scalar(select(Order).where(Order.reference == order_reference.upper(), Order.customer_phone == phone).with_for_update().execution_options(populate_existing=True))
    if order is None:
        raise ResourceNotFoundError("Order not found")
    request_hash = fingerprint([str(order.id), money(amount)])
    previous = await session.scalar(select(PaymentInitialization).where(PaymentInitialization.order_id == order.id, PaymentInitialization.idempotency_key == idempotency_key))
    if previous is not None:
        if previous.request_fingerprint != request_hash:
            raise ConflictError("Idempotency key was used for a different payment request")
        payment = await session.get(Payment, previous.payment_id)
        if payment is None:
            raise ResourceNotFoundError("Payment not found")
        return _initialization_output(payment, previous)
    if order.status not in {"pending", "confirmed", "procured", "in_transit", "ready"} or (order.status == "pending" and order.quote_expires_at <= datetime.now(UTC)):
        raise ConflictError("Order is not eligible for payment")
    if order.batch_id and order.status == "pending":
        batch = await session.get(ProcurementBatch, order.batch_id)
        if batch is None or batch.status != "open" or batch.closes_at <= datetime.now(UTC):
            raise ConflictError("Procurement payment window has closed")
        if order.moq_campaign_id:
            campaign = await session.get(MoqCampaign, order.moq_campaign_id)
            if campaign is None or campaign.status != "open":
                raise ConflictError("MOQ campaign is closed")
    if await session.scalar(select(Payment.id).where(Payment.order_id == order.id, (Payment.status == "pending") | (Payment.requires_review.is_(True)))):
        raise ConflictError("An existing payment attempt must be resolved first")
    credited = await credited_amount(session, order.id)
    try:
        validate_payment_amount(purchase_type=order.purchase_type, total=order.total_amount, credited=credited, proposed=amount, deposit_percentage=order.required_deposit_percentage)
    except ValueError as exc:
        raise ConflictError("Payment amount does not satisfy order terms") from exc
    payment = Payment(order_id=order.id, reference="PAY-" + secrets.token_hex(16).upper(), provider=provider.name, amount=amount, currency=order.currency, financial_version=order.financial_version, checkout_email=order.customer_email, status="pending", applied_amount=Decimal(0), requires_review=False)
    session.add(payment)
    await session.flush()
    record = PaymentInitialization(order_id=order.id, payment_id=payment.id, idempotency_key=idempotency_key, request_fingerprint=request_hash, state="created")
    session.add(record)
    await record_audit(session, actor_type="system", action="payments.initialize", entity_type="payments", entity_id=str(payment.id), new_values={"order_id": str(order.id), "amount": money(amount), "provider": provider.name})
    await session.commit()

    # The provider call happens only after the database transaction releases locks.
    try:
        initialized = await provider.initialize(payment.reference, payment.checkout_email, amount_to_kobo(amount), payment.currency)
    except ProviderUnavailableError:
        record = await _lock_initialization(session, record.id)
        record.state = "uncertain"
        await session.commit()
        raise
    if initialized.reference != payment.reference:
        record = await _lock_initialization(session, record.id)
        record.state = "uncertain"
        await session.commit()
        raise ProviderUnavailableError("Payment provider returned an invalid reference")
    record = await _lock_initialization(session, record.id)
    record.state = "initialized"
    record.authorization_url = initialized.authorization_url
    await session.commit()
    return _initialization_output(payment, record)


async def apply_verified_result(session: AsyncSession, payment_id: UUID, proof: VerificationResult) -> Payment:
    # Read the order ID first, then lock order -> payment -> items consistently.
    payment_order_id = await session.scalar(select(Payment.order_id).where(Payment.id == payment_id))
    if payment_order_id is None:
        raise ResourceNotFoundError("Payment not found")
    order = await session.scalar(select(Order).where(Order.id == payment_order_id).with_for_update().execution_options(populate_existing=True))
    if order is None:
        raise ResourceNotFoundError("Order not found")
    payment = await session.scalar(select(Payment).where(Payment.id == payment_id).with_for_update().execution_options(populate_existing=True))
    if payment is None:
        raise ResourceNotFoundError("Payment not found")
    if payment.applied_amount > 0:
        return payment
    now = datetime.now(UTC)
    previous_status = payment.status
    if proof.status in {"pending", "unknown"}:
        payment.verified_at = now
        await session.commit()
        return payment
    if proof.status in {"failed", "abandoned"}:
        if payment.status != "successful":
            payment.status = proof.status
            payment.verified_at = now
            payment.requires_review = False
            payment.reconciliation_reason = None
            await record_audit(session, actor_type="system", action="payments.verify", entity_type="payments", entity_id=str(payment.id), old_values={"status": previous_status}, new_values={"status": payment.status, "requires_review": False})
            await session.commit()
        return payment
    if proof.status != "success":
        payment.requires_review = True
        payment.reconciliation_reason = "unknown_provider_status"
        payment.verified_at = now
        await record_audit(session, actor_type="system", action="payments.verify", entity_type="payments", entity_id=str(payment.id), old_values={"status": previous_status}, new_values={"status": payment.status, "requires_review": True, "reconciliation_reason": payment.reconciliation_reason})
        await session.commit()
        return payment

    amount = Decimal(proof.amount_kobo) / 100 if isinstance(proof.amount_kobo, int) and not isinstance(proof.amount_kobo, bool) and proof.amount_kobo >= 0 else None
    payment.status = "successful"
    payment.actual_received_amount = amount
    payment.actual_received_currency = proof.currency
    payment.payment_channel = proof.channel
    payment.paid_at = proof.paid_at
    payment.verified_at = now
    if proof.transaction_id:
        duplicate = await session.scalar(select(Payment.id).where(Payment.provider_transaction_id == proof.transaction_id, Payment.id != payment.id))
        if duplicate is None:
            payment.provider_transaction_id = proof.transaction_id
    else:
        duplicate = None
    items = (await session.scalars(select(OrderItem).where(OrderItem.order_id == order.id).order_by(OrderItem.id).with_for_update())).all()
    credited = await credited_amount(session, order.id)
    batch = await session.get(ProcurementBatch, order.batch_id) if order.batch_id else None
    reason = None
    if proof.reference != payment.reference:
        reason = "reference_mismatch"
    elif duplicate is not None:
        reason = "duplicate_provider_transaction"
    elif not proof.transaction_id:
        reason = "missing_provider_transaction"
    elif amount is None:
        reason = "invalid_received_amount"
    elif proof.currency != payment.currency:
        reason = "currency_mismatch"
    elif amount != payment.amount:
        reason = "amount_mismatch"
    elif order.financial_version != payment.financial_version:
        reason = "stale_financial_version"
    elif batch and batch.status == "cancelled":
        reason = "batch_cancelled"
    elif batch and order.status == "pending" and batch.status in {"closed", "procured", "in_transit", "arrived"}:
        reason = "batch_finalized"
    elif batch and order.status == "pending" and proof.paid_at is not None and proof.paid_at > batch.closes_at:
        reason = "late_batch_payment"
    elif batch and order.status == "pending" and payment.provider == "paystack" and proof.paid_at is None:
        reason = "missing_provider_payment_time"
    elif order.status == "pending" and now > order.quote_expires_at and (proof.paid_at is None or proof.paid_at > order.quote_expires_at):
        reason = "late_payment"
    elif order.status not in {"pending", "confirmed", "procured", "in_transit", "ready"}:
        reason = "order_not_payable"
    elif amount > outstanding_balance(order.total_amount, credited):
        reason = "overpayment"
    elif order.purchase_type == "in_stock" and any(item.reservation_status != "reserved" for item in items):
        reason = "reservation_unavailable"
    elif order.status == "pending" and credited + amount < required_initial_payment(order.total_amount, order.required_deposit_percentage):
        reason = "deposit_not_met"

    if reason:
        payment.requires_review = True
        payment.reconciliation_reason = reason
    else:
        if amount is None:
            raise RuntimeError("Verified payment amount is missing")
        payment.requires_review = False
        payment.reconciliation_reason = None
        payment.applied_amount = amount
        payment.applied_at = now
        if order.status == "pending" and credited + amount >= required_initial_payment(order.total_amount, order.required_deposit_percentage):
            order.status = "confirmed"
            order.confirmed_at = now
            order.version += 1
        if order.purchase_type == "in_stock":
            for item in items:
                item.reservation_status = "committed"

    await record_audit(session, actor_type="system", action="payments.verify", entity_type="payments", entity_id=str(payment.id), old_values={"status": previous_status}, new_values={"status": payment.status, "applied_amount": str(payment.applied_amount), "requires_review": payment.requires_review, "reconciliation_reason": payment.reconciliation_reason})
    if payment.applied_amount > 0:
        await queue_event(session, order, "balance_payment_confirmed" if credited > 0 else "payment_confirmed", str(payment.id))
    await session.commit()
    return payment
