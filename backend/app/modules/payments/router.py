# ruff: noqa: B008
from decimal import Decimal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import ResourceNotFoundError
from app.db.session import get_db
from app.modules.catalogue.router import staff_permission
from app.modules.customers.schemas import normalize_phone
from app.modules.identity.dependencies import require_permission
from app.modules.identity.models import User
from app.modules.orders.models import Order
from app.modules.orders.service import check_public_rate_limit, money
from app.modules.payments.models import Payment
from app.modules.payments.provider import (
    MockPaymentProvider,
    PaymentProvider,
    select_payment_provider,
)
from app.modules.payments.service import (
    apply_verified_result,
    credited_amount,
    initialize_payment,
    outstanding_balance,
    set_mock_outcome,
)

router = APIRouter(tags=["payments"])


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid")


class PaymentInitialize(Input):
    order_reference: str = Field(min_length=32, max_length=32)
    phone_number: str = Field(min_length=8, max_length=32)
    amount: Decimal = Field(gt=0, max_digits=14, decimal_places=2)
    idempotency_key: str = Field(min_length=8, max_length=100)

    @field_validator("amount", mode="before")
    @classmethod
    def require_decimal_string(cls, value):
        if not isinstance(value, str):
            raise ValueError("Amount must be a decimal string")  # noqa: TRY004
        return value


class PaymentVerify(Input):
    order_reference: str = Field(min_length=32, max_length=32)
    phone_number: str = Field(min_length=8, max_length=32)
    payment_reference: str = Field(min_length=8, max_length=100)


class MockOutcome(PaymentVerify):
    outcome: str = Field(pattern="^(successful|failed|pending)$")


class Reconcile(Input):
    action: str = Field(pattern="^(reverify|acknowledge)$")
    reason: str = Field(min_length=3, max_length=500)


def provider_for(request: Request) -> PaymentProvider:
    provider = request.app.state.payment_provider
    return provider if provider is not None else select_payment_provider(request.app.state.settings)


async def enforce_limit(request: Request, session: AsyncSession, action: str) -> None:
    config = request.app.state.settings
    limit = config.payment_initialize_rate_limit_per_15_minutes if action == "payment_initialize" else config.payment_verify_rate_limit_per_15_minutes
    retry = await check_public_rate_limit(session, action=action, ip=request.client.host if request.client else "unknown", secret=config.jwt_secret, limit=limit, window_seconds=900)
    if retry:
        raise HTTPException(status_code=429, headers={"Retry-After": str(retry)})


async def safe_result(session: AsyncSession, payment: Payment) -> dict:
    order = await session.get(Order, payment.order_id)
    credited = await credited_amount(session, order.id)
    return {"payment_reference": payment.reference, "payment_status": payment.status, "requires_review": payment.requires_review, "status": order.status, "paid_amount": money(credited), "outstanding_balance": money(outstanding_balance(order.total_amount, credited)), "currency": order.currency}


@router.post("/payments/initialize", status_code=201)
async def guest_initialize(payload: PaymentInitialize, request: Request, session: AsyncSession = Depends(get_db)):
    await enforce_limit(request, session, "payment_initialize")
    try:
        return await initialize_payment(session, payload.order_reference, payload.phone_number, payload.amount, payload.idempotency_key, provider_for(request))
    except ValueError as exc:
        raise HTTPException(status_code=422) from exc


@router.post("/payments/verify")
async def guest_verify(payload: PaymentVerify, request: Request, session: AsyncSession = Depends(get_db)):
    await enforce_limit(request, session, "payment_verify")
    try:
        phone = normalize_phone(payload.phone_number)
    except ValueError as exc:
        raise ResourceNotFoundError("Order not found") from exc
    payment = await session.scalar(select(Payment).join(Order, Order.id == Payment.order_id).where(Order.reference == payload.order_reference.upper(), Order.customer_phone == phone, Payment.reference == payload.payment_reference))
    if payment is None:
        raise ResourceNotFoundError("Order not found")
    payment_id = payment.id
    await session.rollback()
    proof = await provider_for(request).verify(payload.payment_reference)
    payment = await apply_verified_result(session, payment_id, proof)
    return await safe_result(session, payment)


@router.post("/payments/mock/outcome")
async def guest_mock_outcome(payload: MockOutcome, request: Request, session: AsyncSession = Depends(get_db)):
    config = request.app.state.settings
    provider = request.app.state.payment_provider
    if (
        config.app_env != "development"
        or config.payment_provider != "mock"
        or not isinstance(provider, MockPaymentProvider)
        or not request.client
        or request.client.host not in {"127.0.0.1", "::1"}
    ):
        raise HTTPException(status_code=404)
    await enforce_limit(request, session, "payment_verify")
    return await set_mock_outcome(session, provider, payload.order_reference, payload.phone_number, payload.payment_reference, payload.outcome)


@router.get("/admin/payments")
async def list_payments(status: str | None = None, requires_review: bool | None = None, order_id: UUID | None = None, search: str | None = Query(None, max_length=100), limit: int = Query(20, ge=1, le=100), offset: int = Query(0, ge=0), session: AsyncSession = Depends(get_db), user: User = Depends(staff_permission("payments.read"))):
    query = select(Payment, Order).join(Order, Order.id == Payment.order_id)
    if status:
        query = query.where(Payment.status == status)
    if requires_review is not None:
        query = query.where(Payment.requires_review == requires_review)
    if order_id is not None:
        query = query.where(Payment.order_id == order_id)
    if search and search.strip():
        term = "%" + search.strip().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
        query = query.where(or_(Payment.reference.ilike(term, escape="\\"), Order.reference.ilike(term, escape="\\"), Order.customer_name.ilike(term, escape="\\"), Order.customer_phone.ilike(term, escape="\\")))
    total = await session.scalar(select(func.count()).select_from(query.subquery()))
    rows = (await session.execute(query.order_by(Payment.created_at.desc(), Payment.id).limit(limit).offset(offset))).all()
    return {"items": [{"id": payment.id, "order_id": payment.order_id, "order_reference": order.reference, "customer_name": order.customer_name, "reference": payment.reference, "status": payment.status, "amount": money(payment.amount), "applied_amount": money(payment.applied_amount), "currency": payment.currency, "requires_review": payment.requires_review, "created_at": payment.created_at} for payment, order in rows], "total": total, "limit": limit, "offset": offset}


@router.get("/admin/payments/{identifier}")
async def get_payment(identifier: UUID, session: AsyncSession = Depends(get_db), user: User = Depends(staff_permission("payments.read"))):
    payment = await session.get(Payment, identifier)
    if payment is None:
        raise ResourceNotFoundError()
    order = await session.get(Order, payment.order_id)
    result = {"id": payment.id, "order_id": payment.order_id, "order_reference": order.reference, "customer_name": order.customer_name, "reference": payment.reference, "status": payment.status, "amount": money(payment.amount), "currency": payment.currency, "applied_amount": money(payment.applied_amount), "requires_review": payment.requires_review, "created_at": payment.created_at}
    if user.role.name == "owner":
        result.update({"actual_received_amount": money(payment.actual_received_amount) if payment.actual_received_amount is not None else None, "actual_received_currency": payment.actual_received_currency, "reconciliation_reason": payment.reconciliation_reason, "reviewed_at": payment.reviewed_at, "reviewed_by": payment.reviewed_by})
    return result


@router.post("/admin/payments/{identifier}/verify")
async def staff_verify(identifier: UUID, request: Request, session: AsyncSession = Depends(get_db), user: User = Depends(staff_permission("payments.verify"))):
    payment = await session.get(Payment, identifier)
    if payment is None:
        raise ResourceNotFoundError()
    reference = payment.reference
    await session.rollback()
    proof = await provider_for(request).verify(reference)
    return await safe_result(session, await apply_verified_result(session, identifier, proof))


@router.post("/admin/payments/{identifier}/reconcile")
async def owner_reconcile(identifier: UUID, payload: Reconcile, request: Request, session: AsyncSession = Depends(get_db), user: User = Depends(require_permission("payments.reconcile"))):
    payment = await session.get(Payment, identifier)
    if payment is None:
        raise ResourceNotFoundError()
    if payload.action == "reverify":
        reference = payment.reference
        await session.rollback()
        proof = await provider_for(request).verify(reference)
        return await safe_result(session, await apply_verified_result(session, identifier, proof))
    if not payment.requires_review:
        raise HTTPException(status_code=409)
    from datetime import UTC, datetime

    from app.modules.audit.service import record_audit
    payment.reviewed_at = datetime.now(UTC)
    payment.reviewed_by = user.id
    await record_audit(session, actor_type="user", actor_id=user.id, action="payments.review", entity_type="payments", entity_id=str(payment.id), new_values={"reviewed": True, "reason": payload.reason})
    await session.commit()
    return await safe_result(session, payment)
