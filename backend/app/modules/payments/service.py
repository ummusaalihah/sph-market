import secrets
from datetime import UTC, datetime
from decimal import ROUND_CEILING, Decimal
from uuid import UUID

from sqlalchemy import func, select, text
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
    ref = payment.provider_reference
    proof = VerificationResult(
        reference=ref,
        status="success" if outcome == "successful" else outcome,
        amount_kobo=amount_to_kobo(payment.combined_total or payment.amount)
        if outcome == "successful"
        else None,
        currency=payment.currency,
        transaction_id=f"mock-{ref}" if outcome == "successful" else None,
        paid_at=datetime.now(UTC) if outcome == "successful" else None,
    )
    provider.set_verification(ref, proof)
    return {"payment_reference": payment.reference, "outcome": outcome}


def amount_to_kobo(amount: Decimal) -> int:
    if (
        not isinstance(amount, Decimal)
        or not amount.is_finite()
        or amount <= 0
        or amount != amount.quantize(CENT)
    ):
        raise ValueError("Payment amount must be a positive whole number of kobo")
    return int(amount * 100)


def required_initial_payment(total: Decimal, percentage: Decimal) -> Decimal:
    if (
        not total.is_finite()
        or total <= 0
        or not percentage.is_finite()
        or not 0 < percentage <= 100
    ):
        raise ValueError("Invalid payment terms")
    return (total * percentage / 100).quantize(CENT, rounding=ROUND_CEILING)


def outstanding_balance(total: Decimal, credited: Decimal) -> Decimal:
    if (
        not total.is_finite()
        or not credited.is_finite()
        or total < 0
        or credited < 0
        or credited > total
    ):
        raise ValueError("Invalid payment balance")
    return (total - credited).quantize(CENT)


def validate_payment_amount(
    *,
    purchase_type: str,
    total: Decimal,
    credited: Decimal,
    proposed: Decimal,
    deposit_percentage: Decimal,
) -> Decimal:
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


async def balance_components(
    session: AsyncSession, order_id: UUID
) -> dict[str, Decimal]:
    direct = await session.scalar(
        select(func.coalesce(func.sum(Payment.applied_amount), 0)).where(
            Payment.order_id == order_id
        )
    )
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
    refunded = await session.scalar(
        select(func.coalesce(func.sum(RefundTransaction.amount), 0))
        .join(Refund, Refund.id == RefundTransaction.refund_id)
        .where(Refund.order_id == order_id, RefundTransaction.status == "successful")
    )
    direct_amount = direct if direct is not None else Decimal(0)
    refunded_amount = refunded if refunded is not None else Decimal(0)
    return {
        "cash": direct_amount,
        "transferred_in": sum((row.credit_amount for row in incoming), Decimal(0)),
        "transferred_out": sum((row.credit_amount for row in outgoing), Decimal(0)),
        "refunded": refunded_amount,
    }


async def credited_amount(session: AsyncSession, order_id: UUID) -> Decimal:
    amounts = await balance_components(session, order_id)
    return (
        amounts["cash"]
        + amounts["transferred_in"]
        - amounts["transferred_out"]
        - amounts["refunded"]
    )


def _initialization_output(payment: Payment, record: PaymentInitialization) -> dict:
    return {
        "payment_reference": payment.reference,
        "amount": money(payment.combined_total or payment.amount),
        "currency": payment.currency,
        "status": payment.status,
        "authorization_url": record.authorization_url,
    }


async def _lock_initialization(
    session: AsyncSession, initialization_id: UUID
) -> PaymentInitialization:
    record = await session.scalar(
        select(PaymentInitialization)
        .where(PaymentInitialization.id == initialization_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if record is None:
        raise ResourceNotFoundError("Payment initialization not found")
    return record


async def check_payment_window(session: AsyncSession, order: Order) -> None:
    if order.status not in {
        "pending",
        "confirmed",
        "procured",
        "in_transit",
        "ready",
    } or (order.status == "pending" and order.quote_expires_at <= datetime.now(UTC)):
        raise ConflictError("Order is not eligible for payment")
    if order.batch_id and order.status == "pending":
        batch = await session.get(ProcurementBatch, order.batch_id)
        if (
            batch is None
            or batch.status != "open"
            or batch.closes_at <= datetime.now(UTC)
        ):
            raise ConflictError("Procurement payment window has closed")
        if order.moq_campaign_id:
            campaign = await session.get(MoqCampaign, order.moq_campaign_id)
            if campaign is None or campaign.status != "open":
                raise ConflictError("MOQ campaign is closed")


async def _check_share(session: AsyncSession, order: Order, amount: Decimal) -> None:
    if await session.scalar(
        select(Payment.id).where(
            Payment.order_id == order.id,
            (Payment.status == "pending") | (Payment.requires_review.is_(True)),
        )
    ):
        raise ConflictError("An existing payment attempt must be resolved first")
    credited = await credited_amount(session, order.id)
    try:
        validate_payment_amount(
            purchase_type=order.purchase_type,
            total=order.total_amount,
            credited=credited,
            proposed=amount,
            deposit_percentage=order.required_deposit_percentage,
        )
    except ValueError as exc:
        raise ConflictError("Payment amount does not satisfy order terms") from exc


async def initialize_payment(
    session: AsyncSession,
    order_reference: str,
    phone: str,
    amount: Decimal,
    idempotency_key: str,
    provider: PaymentProvider,
) -> dict:
    try:
        phone = normalize_phone(phone)
    except ValueError as exc:
        raise ResourceNotFoundError("Order not found") from exc
    return await initialize_allocations(
        session,
        {order_reference.upper(): amount},
        amount,
        idempotency_key,
        provider,
        phone=phone,
    )


async def initialize_allocations(
    session: AsyncSession,
    shares: dict[str, Decimal],
    total: Decimal,
    idempotency_key: str,
    provider: PaymentProvider,
    *,
    phone: str | None = None,
    digest: str | None = None,
) -> dict:
    if (
        not 8 <= len(idempotency_key) <= 100
        or not idempotency_key.replace("-", "").replace("_", "").isalnum()
    ):
        raise ValueError("Invalid idempotency key")
    combined = len(shares) > 1
    if not shares or sum(amount_to_kobo(v) for v in shares.values()) != amount_to_kobo(
        total
    ):
        raise ConflictError("Payment allocations must add up to the checkout amount")
    if combined and not digest or not (phone or digest):
        raise ResourceNotFoundError("Order not found")
    combined_key = fingerprint([digest, idempotency_key]) if combined else None
    if combined_key:
        await session.execute(
            text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"),
            {"key": "combined:" + combined_key},
        )
    orders = list(
        await session.scalars(
            select(Order)
            .where(
                Order.reference.in_(shares),
                Order.guest_digest == digest
                if digest
                else Order.customer_phone == phone,
            )
            .order_by(Order.id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
    )
    if (
        len(orders) != len(shares)
        or len({(o.customer_id, o.customer_phone, o.currency) for o in orders}) != 1
    ):
        raise ResourceNotFoundError(
            "Select orders for the same customer on this device"
        )
    first = orders[0]
    request_hash = (
        fingerprint([[str(o.id), money(shares[o.reference])] for o in orders])
        if combined
        else fingerprint([str(first.id), money(total)])
    )
    existing = (
        await session.execute(
            select(PaymentInitialization, Payment)
            .join(Payment, Payment.id == PaymentInitialization.payment_id)
            .where(
                Payment.combined_key == combined_key
                if combined
                else (PaymentInitialization.order_id == first.id)
                & (PaymentInitialization.idempotency_key == idempotency_key)
            )
        )
    ).first()
    for order in orders:
        await check_payment_window(session, order)
    if existing:
        record, payment = existing
        if record.request_fingerprint != request_hash:
            raise ConflictError(
                "Idempotency key was used for a different payment request"
            )
        members = (
            list(
                await session.scalars(
                    select(Payment).where(
                        Payment.combined_reference == payment.reference
                    )
                )
            )
            if combined
            else [payment]
        )
        versions = {o.id: o.financial_version for o in orders}
        if len(members) != len(orders) or any(
            p.status != "pending"
            or p.requires_review
            or p.provider != provider.name
            or p.financial_version != versions.get(p.order_id)
            for p in members
        ):
            raise ConflictError("Check the existing payment status before continuing")
        return _initialization_output(payment, record)
    for order in orders:
        await _check_share(session, order, shares[order.reference])
    anchor = "PAY-" + secrets.token_hex(16).upper()
    payments = []
    for order in orders:
        amount = shares[order.reference]
        payment = Payment(
            order_id=order.id,
            reference=anchor
            if not payments
            else "PAY-" + secrets.token_hex(16).upper(),
            combined_reference=anchor if combined else None,
            combined_total=total if combined else None,
            combined_key=combined_key if not payments else None,
            provider=provider.name,
            amount=amount,
            currency=order.currency,
            financial_version=order.financial_version,
            checkout_email=order.customer_email,
            status="pending",
            applied_amount=Decimal(0),
            requires_review=False,
        )
        session.add(payment)
        await session.flush()
        payments.append(payment)
        await record_audit(
            session,
            actor_type="system",
            action="payments.initialize",
            entity_type="payments",
            entity_id=str(payment.id),
            new_values={
                "order_id": str(order.id),
                "amount": money(amount),
                "provider": provider.name,
                "checkout": anchor,
            },
        )
    payment = payments[0]
    record = PaymentInitialization(
        order_id=first.id,
        payment_id=payment.id,
        idempotency_key=combined_key or idempotency_key,
        request_fingerprint=request_hash,
        state="created",
    )
    session.add(record)
    await session.commit()

    # The provider call happens only after the database transaction releases locks.
    try:
        initialized = await provider.initialize(
            payment.reference,
            payment.checkout_email,
            amount_to_kobo(total),
            payment.currency,
        )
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


async def _validate_allocation(session, order, payment, proof, now):
    amount = payment.amount
    items = (
        await session.scalars(
            select(OrderItem)
            .where(OrderItem.order_id == order.id)
            .order_by(OrderItem.id)
            .with_for_update()
        )
    ).all()
    credited = await credited_amount(session, order.id)
    batch = (
        await session.get(ProcurementBatch, order.batch_id) if order.batch_id else None
    )
    reason = None
    if order.financial_version != payment.financial_version:
        reason = "stale_financial_version"
    elif batch and batch.status == "cancelled":
        reason = "batch_cancelled"
    elif (
        batch
        and order.status == "pending"
        and batch.status in {"closed", "procured", "in_transit", "arrived"}
    ):
        reason = "batch_finalized"
    elif (
        batch
        and order.status == "pending"
        and proof.paid_at is not None
        and proof.paid_at > batch.closes_at
    ):
        reason = "late_batch_payment"
    elif (
        batch
        and order.status == "pending"
        and payment.provider == "paystack"
        and proof.paid_at is None
    ):
        reason = "missing_provider_payment_time"
    elif (
        order.status == "pending"
        and now > order.quote_expires_at
        and (proof.paid_at is None or proof.paid_at > order.quote_expires_at)
    ):
        reason = "late_payment"
    elif order.status not in {
        "pending",
        "confirmed",
        "procured",
        "in_transit",
        "ready",
    }:
        reason = "order_not_payable"
    elif amount > outstanding_balance(order.total_amount, credited):
        reason = "overpayment"
    elif order.purchase_type == "in_stock" and any(
        item.reservation_status != "reserved" for item in items
    ):
        reason = "reservation_unavailable"
    elif order.status == "pending" and credited + amount < required_initial_payment(
        order.total_amount, order.required_deposit_percentage
    ):
        reason = "deposit_not_met"

    return reason, items, credited


async def _credit_allocation(session, order, payment, items, credited, now):
    amount = payment.amount
    payment.applied_amount = amount
    payment.balance_at_issue = outstanding_balance(
        order.total_amount, credited + amount
    )
    payment.applied_at = now
    if order.status == "pending" and credited + amount >= required_initial_payment(
        order.total_amount, order.required_deposit_percentage
    ):
        order.status = "confirmed"
        order.confirmed_at = now
        order.version += 1
    if order.purchase_type == "in_stock":
        for item in items:
            item.reservation_status = "committed"

    from app.modules.orders.receipt import capture

    payment.receipt_snapshot = await capture(session, order, payment, items, credited)
    payment.receipt_next_attempt = now
    await queue_event(
        session,
        order,
        "balance_payment_confirmed" if credited > 0 else "payment_confirmed",
        str(payment.id),
        payment_id=payment.id,
        amount_parameters=[
            money(payment.applied_amount),
            money(payment.balance_at_issue),
        ],
    )


async def _record_provider_receipt(session, payment, proof, expected, now):
    amount = (
        Decimal(proof.amount_kobo) / 100
        if isinstance(proof.amount_kobo, int)
        and not isinstance(proof.amount_kobo, bool)
        and proof.amount_kobo >= 0
        else None
    )
    payment.status = "successful"
    payment.provider_fee = (
        Decimal(proof.fee_kobo) / 100
        if type(proof.fee_kobo) is int
        and amount is not None
        and 0 <= proof.fee_kobo <= amount * 100
        else None
    )
    payment.actual_received_amount = amount
    # Keep the gross provider receipt. A buyer-paid fee is never order credit.
    if (
        payment.provider == "paystack"
        and amount is not None
        and payment.provider_fee is not None
        and type(proof.requested_kobo) is int
        and proof.requested_kobo == expected * 100
        and amount - payment.provider_fee == expected
    ):
        amount = expected
    payment.actual_received_currency = proof.currency
    payment.payment_channel = proof.channel
    payment.paid_at = proof.paid_at
    payment.verified_at = now
    transaction_changed = bool(
        payment.provider_transaction_id
        and payment.provider_transaction_id != proof.transaction_id
    )
    if proof.transaction_id:
        await session.execute(
            text("SELECT pg_advisory_xact_lock(hashtextextended(:key,0))"),
            {"key": "payment-txn:" + proof.transaction_id},
        )
        duplicate = await session.scalar(
            select(Payment.id).where(
                Payment.provider_transaction_id == proof.transaction_id,
                Payment.id != payment.id,
            )
        )
        if duplicate is None and not transaction_changed:
            payment.provider_transaction_id = proof.transaction_id
    else:
        duplicate = None
    if duplicate is not None:
        return "duplicate_provider_transaction"
    if not proof.transaction_id:
        return "missing_provider_transaction"
    if transaction_changed:
        return "provider_transaction_changed"
    if amount is None:
        return "invalid_received_amount"
    if proof.currency != payment.currency:
        return "currency_mismatch"
    if amount != expected:
        return "amount_mismatch"
    return None


async def apply_verified_result(
    session: AsyncSession,
    payment_id: UUID,
    proof: VerificationResult,
    *,
    provider_name: str | None = None,
) -> Payment:
    # Lock all affected orders in the same order as initialization, then payments.
    key = (
        await session.execute(
            select(Payment.order_id, Payment.combined_reference).where(
                Payment.id == payment_id
            )
        )
    ).first()
    if not key:
        raise ResourceNotFoundError("Payment not found")
    members = (
        Payment.combined_reference == key.combined_reference
        if key.combined_reference
        else Payment.id == payment_id
    )
    orders = {
        o.id: o
        for o in await session.scalars(
            select(Order)
            .where(Order.id.in_(select(Payment.order_id).where(members)))
            .order_by(Order.id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
    }
    payments = list(
        await session.scalars(
            select(Payment)
            .where(members)
            .order_by(Payment.order_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
    )
    target = next(p for p in payments if p.id == payment_id)
    anchor = next(p for p in payments if p.reference == target.provider_reference)
    if any(p.applied_amount > 0 for p in payments):
        if not all(p.applied_amount == p.amount for p in payments):
            raise ConflictError("Incomplete payment allocation requires investigation")
        return target
    if anchor.status == "successful" and proof.status != "success":
        return target

    now = datetime.now(UTC)
    prior = {p.id: p.status for p in payments}
    reason = None
    contexts = []
    if provider_name is not None and anchor.provider != provider_name:
        reason = "provider_mismatch"
    elif proof.reference != anchor.reference:
        reason = "reference_mismatch"
    elif proof.status in {"pending", "unknown"}:
        for p in payments:
            p.verified_at = now
        await session.commit()
        return target
    elif proof.status in {"failed", "abandoned"}:
        for p in payments:
            p.status = proof.status
            p.verified_at = now
    elif proof.status != "success":
        reason = "unknown_provider_status"
    else:
        expected = anchor.combined_total or anchor.amount
        reason = await _record_provider_receipt(session, anchor, proof, expected, now)
        if sum(p.amount for p in payments) != expected or any(
            p.combined_total != anchor.combined_total
            or p.provider != anchor.provider
            or p.currency != anchor.currency
            or orders[p.order_id].customer_id != orders[anchor.order_id].customer_id
            for p in payments
        ):
            reason = "allocation_mismatch"
        for p in payments:
            p.status = "successful"
            p.verified_at = now
            p.paid_at = proof.paid_at
            p.payment_channel = proof.channel
            if not reason:
                order = orders[p.order_id]
                reason, items, credited = await _validate_allocation(
                    session, order, p, proof, now
                )
                contexts.append((order, p, items, credited))
    # No allocation, stock commitment, receipt or notification until every check passes.
    if not reason:
        for order, p, items, credited in contexts:
            await _credit_allocation(session, order, p, items, credited, now)
    for p in payments:
        p.requires_review = bool(reason)
        p.reconciliation_reason = reason
        await record_audit(
            session,
            actor_type="system",
            action="payments.verify",
            entity_type="payments",
            entity_id=str(p.id),
            old_values={"status": prior[p.id]},
            new_values={
                "status": p.status,
                "checkout": anchor.reference,
                "requested_kobo": proof.requested_kobo,
                "received": str(p.actual_received_amount),
                "provider_fee": str(p.provider_fee),
                "applied_amount": str(p.applied_amount),
                "requires_review": p.requires_review,
                "reconciliation_reason": reason,
            },
        )
    await session.commit()
    return target
