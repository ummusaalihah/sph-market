"""Device-scoped guest access. A phone match never enrolls an order."""

import secrets
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import jwt
from sqlalchemy import func, or_, select, update
from sqlalchemy.orm import undefer

from app.core.exceptions import ConflictError, ResourceNotFoundError
from app.modules.catalogue.models import Product, ProductImage, ProductVariant
from app.modules.customers.schemas import normalize_phone
from app.modules.orders.models import CheckoutRequest, Order, OrderItem
from app.modules.orders.service import fingerprint, money, track_order
from app.modules.payments.models import Payment, PaymentInitialization
from app.modules.payments.service import (
    apply_verified_result,
    balance_components,
    check_payment_window,
)
from app.modules.procurement.models import MoqCampaign, ProcurementBatch


def active(secret, token):
    if len(secret.encode()) < 32 or not token:
        return None
    try:
        claims = jwt.decode(
            token,
            secret,
            algorithms=["HS256"],
            audience="storefront-device",
            options={"require": ["exp", "jti"]},
        )
    except jwt.PyJWTError:
        return None
    return fingerprint(claims["jti"])


def begin(secret, token):
    if len(secret.encode()) < 32:
        raise RuntimeError("Configure the checkout signing key")
    if active(secret, token):
        return token
    return jwt.encode(
        {
            "aud": "storefront-device",
            "jti": secrets.token_urlsafe(32),
            "exp": datetime.now(UTC) + timedelta(hours=24),
        },
        secret,
        algorithm="HS256",
    )


async def forget(session, digest):
    if digest:
        await session.execute(
            update(Order).where(Order.guest_digest == digest).values(guest_digest=None)
        )
        await session.commit()


async def authorize(
    session, digest, reference=None, phone=None, payment_reference=None
):
    query = select(Order)
    if payment_reference:
        query = query.join(Payment).where(Payment.reference == payment_reference)
    if reference:
        query = query.where(Order.reference == reference.upper())
    if reference and phone:
        try:
            query = query.where(Order.customer_phone == normalize_phone(phone))
        except ValueError as exc:
            raise ResourceNotFoundError() from exc
    elif digest:
        query = query.where(Order.guest_digest == digest)
    else:
        raise ResourceNotFoundError()
    order = await session.scalar(query)
    if order is None:
        raise ResourceNotFoundError()
    return order


async def recover(session, digest, key):
    # Serialize with creation so a lost response can be recovered without resubmission.
    from sqlalchemy import text

    await session.execute(
        text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"),
        {"key": f"checkout:web:{key}"},
    )
    checkout = await session.scalar(
        select(CheckoutRequest).where(
            CheckoutRequest.scope == "web", CheckoutRequest.idempotency_key == key
        )
    )
    if not checkout:
        return {"created": False}
    references = [o["reference"] for o in checkout.result["orders"]]
    ids = list(
        await session.scalars(
            select(Order.id).where(
                Order.guest_digest == digest, Order.reference.in_(references)
            )
        )
    )
    if len(ids) != len(references):
        return {"created": False}
    return {
        "created": True,
        "offers": list(
            await session.scalars(
                select(OrderItem.offer_id).where(OrderItem.order_id.in_(ids))
            )
        ),
    }


async def history(session, digest, tab, offset):
    filters = {
        "awaiting": ["pending"],
        "processing": [
            "confirmed",
            "procured",
            "in_transit",
            "ready",
            "awaiting_moq_resolution",
        ],
        "completed": ["completed"],
        "closed": ["expired", "cancelled", "rolled_over"],
    }
    query = select(Order).where(Order.guest_digest == digest)
    if tab in filters:
        query = query.where(Order.status.in_(filters[tab]))
    total = await session.scalar(select(func.count()).select_from(query.subquery()))
    rows = await session.scalars(
        query.order_by(Order.created_at.desc(), Order.id).offset(offset).limit(6)
    )
    return {
        "total": total,
        "items": [
            {
                **await summary(session, o, digest),
                "customer_group": fingerprint(
                    [digest, str(o.customer_id), o.customer_phone]
                ),
            }
            for o in rows
        ],
    }


async def _can_resume_group(session, payment, digest):
    if not digest:
        return False
    rows = (
        await session.execute(
            select(Order, Payment)
            .join(Payment, Payment.order_id == Order.id)
            .where(Payment.combined_reference == payment.reference)
        )
    ).all()
    for order, part in rows:
        if (
            order.guest_digest != digest
            or part.status != "pending"
            or part.requires_review
            or part.financial_version != order.financial_version
        ):
            return False
        try:
            await check_payment_window(session, order)
        except ConflictError:
            return False
    return sum(part.amount for _, part in rows) == payment.combined_total


async def summary(session, order, digest=None):
    data = await track_order(session, order.reference, order.customer_phone)
    data.update(
        {k: money(v) for k, v in (await balance_components(session, order.id)).items()}
    )
    batch = (
        await session.get(ProcurementBatch, order.batch_id) if order.batch_id else None
    )
    campaign = (
        await session.get(MoqCampaign, order.moq_campaign_id)
        if order.moq_campaign_id
        else None
    )
    now = datetime.now(UTC)
    deadline = (
        min(order.quote_expires_at, batch.closes_at)
        if batch
        else order.quote_expires_at
    )
    open_window = order.status != "pending" or (
        deadline > now
        and (not batch or batch.status == "open")
        and (not campaign or campaign.status == "open")
    )
    due = Decimal(data["outstanding_balance"])
    payable = (
        open_window
        and due > 0
        and order.status in {"pending", "confirmed", "procured", "in_transit", "ready"}
        and (order.purchase_type != "in_stock" or order.status == "pending")
    )
    attempts = []
    for p, init in await session.execute(
        select(Payment, PaymentInitialization)
        .options(undefer(Payment.receipt_snapshot))
        .outerjoin(
            PaymentInitialization, PaymentInitialization.payment_id == Payment.id
        )
        .where(Payment.order_id == order.id)
        .order_by(Payment.created_at.desc())
    ):
        applied = (
            p.status == "successful"
            and p.applied_amount > 0
            and p.verified_at
            and p.applied_at
        )
        attempts.append(
            {
                "reference": p.reference,
                "status": p.status,
                "review": p.requires_review,
                "requested": money(p.amount),
                "credited": money(p.applied_amount),
                "receipt": "SPH-" + p.reference if applied else None,
                "issued_at": p.applied_at,
                "receipt_method": (p.receipt_snapshot or {}).get("method")
                if applied
                else None,
                "masked_customer": (p.receipt_snapshot or {}).get("customer")
                if applied
                else None,
                "prior": (p.receipt_snapshot or {}).get("prior") if applied else None,
                "combined_reference": p.combined_reference,
                "combined_total": money(p.combined_total) if p.combined_total else None,
                "paid": money(
                    p.applied_amount
                    if p.combined_reference
                    else p.actual_received_amount
                )
                if applied
                else None,
                "buyer_fee": (p.receipt_snapshot or {}).get("buyer_fee")
                if applied
                else None,
                "balance_at_issue": money(p.balance_at_issue)
                if p.balance_at_issue is not None
                else None,
                "resume_url": init.authorization_url
                if init
                and payable
                and p.status == "pending"
                and not p.requires_review
                and p.financial_version == order.financial_version
                and p.amount <= due
                and (
                    not p.combined_reference
                    or await _can_resume_group(session, p, digest)
                )
                else None,
            }
        )
    blocked = any(a["review"] or a["status"] == "pending" for a in attempts)
    events = [
        ("Order placed", order.created_at),
        ("Order confirmed", order.confirmed_at),
        ("Qualified for procurement", order.procurement_qualified_at),
    ]
    if campaign and campaign.status in {"successful", "unsuccessful", "cancelled"}:
        events.append(("Campaign " + campaign.status, campaign.closed_at))
    if batch and order.status in {"procured", "in_transit", "ready", "completed"}:
        events.extend(
            [
                ("Procured", batch.procured_at),
                ("In transit", batch.shipped_at),
                ("Batch arrived", batch.arrived_at),
            ]
        )
    events.extend(
        [
            ("Completed", order.completed_at),
            ("Cancelled", order.cancelled_at),
            ("Expired", order.expired_at),
        ]
    )
    photos = {}
    for sku, url in await session.execute(
        select(ProductVariant.sku, ProductImage.image_url)
        .join(Product, Product.id == ProductVariant.product_id)
        .join(ProductImage, ProductImage.product_id == ProductVariant.product_id)
        .join(OrderItem, OrderItem.variant_id == ProductVariant.id)
        .where(
            OrderItem.order_id == order.id,
            Product.is_active.is_(True),
            ProductVariant.is_active.is_(True),
            or_(
                ProductImage.variant_id == ProductVariant.id,
                ProductImage.variant_id.is_(None),
            ),
        )
        .order_by(ProductImage.variant_id.is_(None), ProductImage.sort_order)
    ):
        photos.setdefault(sku, url)
    for item in data["items"]:
        item["image"] = photos.get(item["sku"])
    return dict(
        data,
        attempts=attempts,
        can_pay=payable and not blocked,
        collectible=money(due if payable else Decimal(0)),
        deadline=deadline if order.status == "pending" else None,
        timeline=sorted(
            [{"label": k, "at": v} for k, v in events if v], key=lambda e: e["at"]
        ),
    )


async def verify(session, order, reference, provider, digest=None):
    p = await session.scalar(
        select(Payment).where(
            Payment.order_id == order.id, Payment.reference == reference
        )
    )
    if p is None or p.provider != provider.name:
        raise ResourceNotFoundError()
    combined = p.combined_reference
    if not p.applied_amount and not p.requires_review:
        identifier, order_id, reference = p.id, order.id, p.provider_reference
        await session.rollback()
        proof = await provider.verify(reference)
        await apply_verified_result(
            session, identifier, proof, provider_name=provider.name
        )
        order = await session.get(Order, order_id)
    result = await summary(session, order, digest)
    if combined and digest and order.guest_digest == digest:
        allocations = (
            await session.execute(
                select(
                    Order.reference,
                    Payment.amount,
                    Payment.applied_amount,
                    Order.purchase_type,
                )
                .join(Order, Order.id == Payment.order_id)
                .where(
                    Payment.combined_reference == combined,
                    Order.guest_digest == digest,
                    Order.customer_id == order.customer_id,
                )
                .order_by(Order.id)
            )
        ).all()
        result["allocations"] = [
            {
                "reference": r.reference,
                "amount": money(r.amount),
                "credited": money(r.applied_amount),
                "name": r.purchase_type,
            }
            for r in allocations
        ]
    return result
