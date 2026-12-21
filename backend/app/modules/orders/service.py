import hashlib
import json
import secrets
from collections import defaultdict
from datetime import UTC, datetime, timedelta
from decimal import ROUND_CEILING, Decimal
from uuid import UUID

import jwt
from sqlalchemy import delete, func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import ConflictError, ResourceNotFoundError
from app.modules.audit.service import record_audit
from app.modules.catalogue.models import Product, ProductVariant
from app.modules.customers.schemas import normalize_phone
from app.modules.customers.service import find_or_create_guest
from app.modules.notifications.service import queue_event
from app.modules.offers.models import PurchaseOffer
from app.modules.orders.models import CheckoutRequest, Order, OrderItem, PublicRateLimit
from app.modules.orders.schemas import OrderRequest, QuoteRequest
from app.modules.pricing.models import CurrencySettings, ExchangeRate
from app.modules.procurement.models import MoqCampaign, ProcurementBatch
from app.modules.settings.models import BusinessSettings


def canonical(value: object) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), default=str)


def fingerprint(value: object) -> str:
    return hashlib.sha256(canonical(value).encode()).hexdigest()


def money(value: Decimal) -> str:
    return str(value.quantize(Decimal("0.01")))


async def calculate_groups(
    session: AsyncSession, payload: QuoteRequest, *, lock: bool = False
) -> list[dict]:
    if payload.fulfilment_method not in {"pickup", "delivery"}:
        raise ValueError("Invalid fulfilment method")
    settings = await session.get(BusinessSettings, 1)
    if settings is None:
        raise ValueError("Business settings are unavailable")
    quantities: dict[UUID, int] = defaultdict(int)
    for line in payload.items:
        quantities[line.offer_id] += line.quantity
    if any(quantity > 10000 for quantity in quantities.values()):
        raise ValueError("Quantity exceeds the checkout limit")

    groups: dict[str, dict] = {}
    stock_requested: dict[UUID, int] = defaultdict(int)
    stock_available: dict[UUID, int] = {}
    # Acquire each resource class in a stable order before evaluating lines.
    offer_query = (
        select(PurchaseOffer)
        .where(PurchaseOffer.id.in_(quantities))
        .order_by(PurchaseOffer.id)
    )
    if lock:
        offer_query = offer_query.with_for_update()
    offers = {
        offer.id: offer
        for offer in (
            await session.scalars(offer_query.execution_options(populate_existing=True))
        ).all()
    }
    variant_ids = sorted({offer.variant_id for offer in offers.values()}, key=str)
    batch_ids = sorted(
        {offer.batch_id for offer in offers.values() if offer.batch_id}, key=str
    )
    campaign_ids = sorted(
        {offer.moq_campaign_id for offer in offers.values() if offer.moq_campaign_id},
        key=str,
    )

    async def load_rows(model, ids):
        if not ids:
            return {}
        query = select(model).where(model.id.in_(ids)).order_by(model.id)
        if lock:
            query = query.with_for_update()
        return {
            row.id: row
            for row in (
                await session.scalars(query.execution_options(populate_existing=True))
            ).all()
        }

    batches = await load_rows(ProcurementBatch, batch_ids)
    campaigns = await load_rows(MoqCampaign, campaign_ids)
    variants = await load_rows(ProductVariant, variant_ids)
    now = datetime.now(UTC)  # Lock waits may cross the batch deadline.
    for offer_id in sorted(quantities, key=str):
        offer = offers.get(offer_id)
        if offer is None or not offer.is_active or offer.selling_price <= 0:
            raise ConflictError("An offer is no longer available; request a new quote")
        variant = variants.get(offer.variant_id)
        product = await session.get(Product, variant.product_id) if variant else None
        if (
            variant is None
            or product is None
            or not variant.is_active
            or not product.is_active
        ):
            raise ConflictError("A product is no longer available; request a new quote")
        quantity = quantities[offer_id]
        if quantity < offer.min_order_quantity:
            raise ConflictError("Minimum order quantity is not satisfied")
        if offer.purchase_type == "in_stock":
            stock_requested[variant.id] += quantity
            stock_available[variant.id] = variant.stock_quantity
            key = "in_stock"
            batch = None
        else:
            batch = batches.get(offer.batch_id)
            if batch is None or batch.status != "open" or batch.closes_at <= now:
                raise ConflictError("Procurement batch is closed; request a new quote")
            if offer.purchase_type == "moq":
                campaign = campaigns.get(offer.moq_campaign_id)
                if (
                    campaign is None
                    or campaign.batch_id != batch.id
                    or campaign.status != "open"
                ):
                    raise ConflictError("MOQ campaign is closed; request a new quote")
                key = f"moq:{campaign.id}"
            elif offer.purchase_type == "preorder":
                key = f"preorder:{batch.id}"
            else:
                raise ConflictError("Invalid purchase offer")
        if (
            offer.pricing_mode == "dynamic"
            and offer.supplier_currency
            and offer.supplier_currency != "NGN"
        ):
            mode = await session.get(CurrencySettings, offer.supplier_currency)
            rate = (
                await session.get(ExchangeRate, offer.exchange_rate_id)
                if offer.exchange_rate_id
                else None
            )
            if rate is None or (
                mode
                and mode.update_mode == "automatic"
                and rate.effective_at
                < now - timedelta(minutes=settings.rate_max_age_minutes)
            ):
                raise ConflictError("Exchange rate needs an updated quote")

        group = groups.setdefault(
            key,
            {
                "key": key,
                "purchase_type": offer.purchase_type,
                "batch_id": str(offer.batch_id) if offer.batch_id else None,
                "moq_campaign_id": str(offer.moq_campaign_id)
                if offer.moq_campaign_id
                else None,
                "batch_name": batch.name if batch else None,
                "shipping_method": batch.shipping_method if batch else None,
                "closes_at": batch.closes_at.isoformat() if batch else None,
                "estimated_arrival_at": batch.estimated_arrival_at.isoformat()
                if batch and batch.estimated_arrival_at
                else None,
                "fulfilment_method": payload.fulfilment_method,
                "items": [],
                "subtotal": "0.00",
                "shipping_total": "0.00",
                "total_amount": "0.00",
                "required_initial_payment": "0.00",
                "deposit_percentage": "100.00"
                if offer.purchase_type == "in_stock"
                else money(settings.preorder_deposit_percentage),
                "refund_percentage": money(settings.standard_refund_percentage),
            },
        )
        line_subtotal = offer.selling_price * quantity
        line_shipping = offer.shipping_fee * quantity
        group["items"].append(
            {
                "offer_id": str(offer.id),
                "variant_id": str(variant.id),
                "product_name": product.name,
                "variant_name": variant.name,
                "variant_attributes": variant.attributes,
                "sku": variant.sku,
                "quantity": quantity,
                "unit_price": money(offer.selling_price),
                "unit_shipping_fee": money(offer.shipping_fee),
                "exchange_rate_id": str(offer.exchange_rate_id)
                if offer.exchange_rate_id
                else None,
                "estimated_unit_cost": None,
            }
        )
        group["subtotal"] = money(Decimal(group["subtotal"]) + line_subtotal)
        group["shipping_total"] = money(
            Decimal(group["shipping_total"]) + line_shipping
        )
        total = Decimal(group["subtotal"]) + Decimal(group["shipping_total"])
        group["total_amount"] = money(total)
        group["required_initial_payment"] = money(
            (total * Decimal(group["deposit_percentage"]) / 100).quantize(
                Decimal("0.01"), rounding=ROUND_CEILING
            )
        )
    if any(
        stock_requested[variant_id] > stock_available[variant_id]
        for variant_id in stock_requested
    ):
        raise ConflictError("Requested stock is unavailable")
    return [groups[key] for key in sorted(groups)]


async def make_quote(session: AsyncSession, payload: QuoteRequest, secret: str) -> dict:
    if len(secret.encode()) < 32:
        raise RuntimeError("JWT_SECRET must be at least 32 bytes for checkout quotes")
    groups = await calculate_groups(session, payload)
    settings = await session.get(BusinessSettings, 1)
    expires = datetime.now(UTC) + timedelta(minutes=settings.quote_validity_minutes)
    claims = {
        "kind": "checkout_quote",
        "request": payload.model_dump(mode="json"),
        "groups": groups,
        "exp": expires,
    }
    token = jwt.encode(claims, secret, algorithm="HS256")
    return {"groups": groups, "expires_at": expires.isoformat(), "quote_token": token}


async def create_orders(
    session: AsyncSession,
    payload: OrderRequest,
    secret: str,
    *,
    source: str = "web",
    guest_digest: str | None = None,
    checkout_config=None,
    handoff: str | None = None,
    actor_id: UUID | None = None,
) -> dict:
    body = payload.model_dump(mode="json")
    if payload.acceptance is None:
        body.pop("acceptance", None)
    request_hash = fingerprint(body)
    if handoff:
        request_hash = fingerprint([request_hash, handoff])
    if guest_digest:
        request_hash = fingerprint([request_hash, guest_digest])
    await session.execute(
        text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"),
        {"key": f"checkout:{source}:{payload.idempotency_key}"},
    )
    previous = await session.scalar(
        select(CheckoutRequest).where(
            CheckoutRequest.scope == source,
            CheckoutRequest.idempotency_key == payload.idempotency_key,
        )
    )
    if previous:
        if previous.request_fingerprint != request_hash:
            raise ConflictError("Idempotency key was used for a different checkout")
        if guest_digest and not await session.scalar(
            select(Order.id).where(
                Order.guest_digest == guest_digest,
                Order.reference == previous.result["orders"][0]["reference"],
            )
        ):
            raise ResourceNotFoundError()
        return previous.result
    from app.modules.orders.store_config import accepted

    documents = (
        accepted(checkout_config, payload.acceptance)
        if checkout_config and source == "web"
        else None
    )
    accepted_at = datetime.now(UTC) if documents else None
    try:
        claims = jwt.decode(payload.quote_token, secret, algorithms=["HS256"])
    except jwt.PyJWTError as exc:
        raise ConflictError("Quote expired or invalid; request a new quote") from exc
    if claims.get("kind") != "checkout_quote":
        raise ConflictError("Invalid checkout quote")
    if len(set(payload.selected_groups)) != len(payload.selected_groups):
        raise ConflictError("Duplicate shopping group selection")
    quoted = claims["groups"]
    quoted_keys = {group["key"] for group in quoted}
    if not set(payload.selected_groups) <= quoted_keys:
        raise ConflictError("Invalid shopping group selection")
    selected_quoted = [
        group for group in quoted if group["key"] in payload.selected_groups
    ]
    selected_offer_ids = {
        line["offer_id"] for group in selected_quoted for line in group["items"]
    }
    selected_request = QuoteRequest.model_validate(
        {
            "items": [
                line
                for line in claims["request"]["items"]
                if line["offer_id"] in selected_offer_ids
            ],
            "fulfilment_method": claims["request"]["fulfilment_method"],
        }
    )
    if handoff:
        from app.modules.whatsapp.cart import consume

        await consume(
            session, handoff, guest_digest, checkout_config, payload, selected_quoted
        )
    current = await calculate_groups(session, selected_request, lock=True)
    if claims["exp"] <= datetime.now(UTC).timestamp():
        raise ConflictError("Quote expired; request a new quote")
    if current != selected_quoted:
        raise ConflictError("Purchase terms changed; request a new quote")
    customer = await find_or_create_guest(session, payload.customer)
    expiry = datetime.fromtimestamp(claims["exp"], UTC)
    result = {"orders": []}
    for group in current:
        if group["key"] not in payload.selected_groups:
            continue
        order = Order(
            reference=secrets.token_hex(16).upper(),
            customer_id=customer.id,
            batch_id=UUID(group["batch_id"]) if group["batch_id"] else None,
            moq_campaign_id=UUID(group["moq_campaign_id"])
            if group["moq_campaign_id"]
            else None,
            purchase_type=group["purchase_type"],
            source="whatsapp" if handoff else source,
            status="pending",
            fulfilment_method=group["fulfilment_method"],
            currency="NGN",
            subtotal=Decimal(group["subtotal"]),
            shipping_total=Decimal(group["shipping_total"]),
            total_amount=Decimal(group["total_amount"]),
            required_deposit_percentage=Decimal(group["deposit_percentage"]),
            refund_percentage=Decimal(group["refund_percentage"]),
            customer_name=payload.customer.full_name,
            customer_phone=payload.customer.phone_number,
            customer_email=payload.customer.email,
            guest_digest=guest_digest,
            accepted_documents=documents,
            accepted_at=accepted_at,
            messaging_allowed=None
            if "whatsapp_consent" not in payload.customer.model_fields_set
            or source != "web"
            else payload.customer.whatsapp_consent,
            customer_note=payload.customer_note,
            idempotency_key=fingerprint([payload.idempotency_key, group["key"]]),
            idempotency_scope=source,
            request_fingerprint=request_hash,
            quote_expires_at=expiry,
            created_by=actor_id,
        )
        session.add(order)
        await session.flush()
        for line in group["items"]:
            variant_id = UUID(line["variant_id"])
            if group["purchase_type"] == "in_stock":
                variant = await session.get(ProductVariant, variant_id)
                variant.stock_quantity -= line["quantity"]
            item = OrderItem(
                order_id=order.id,
                variant_id=variant_id,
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
                reservation_status="reserved"
                if group["purchase_type"] == "in_stock"
                else "not_required",
            )
            session.add(item)
        result["orders"].append(
            {
                "id": str(order.id),
                "group_key": group["key"],
                "reference": order.reference,
                "status": "pending",
                "purchase_type": order.purchase_type,
                "total_amount": group["total_amount"],
                "required_initial_payment": group["required_initial_payment"],
                "currency": "NGN",
                "quote_expires_at": expiry.isoformat(),
            }
        )
        await record_audit(
            session,
            actor_type="user" if actor_id else "system",
            actor_id=actor_id,
            action="orders.create",
            entity_type="orders",
            entity_id=str(order.id),
            new_values={"source": order.source, "total_amount": group["total_amount"]},
        )
        await queue_event(
            session,
            order,
            "order_received",
            str(order.id),
            amount_parameters=[
                group["required_initial_payment"],
                group["total_amount"],
            ],
        )
    session.add(
        CheckoutRequest(
            scope=source,
            idempotency_key=payload.idempotency_key,
            request_fingerprint=request_hash,
            result=result,
        )
    )
    await session.commit()
    return result


async def release_expired_unpaid(
    session: AsyncSession, *, now: datetime | None = None
) -> int:
    """Skip disputed attempts before limiting, then recheck after acquiring locks."""
    from app.modules.payments.models import Payment, WebhookInbox

    now = now or datetime.now(UTC)
    blocked = []
    if await session.scalar(text("SELECT to_regclass('payments')")):
        blocked.append(
            select(Payment.id).where(
                Payment.order_id == Order.id,
                Payment.status.in_(("pending", "successful")) | Payment.requires_review.is_(True),
            ).exists()
        )
        if await session.scalar(text("SELECT to_regclass('payment_webhook_inbox')")):
            blocked.append(
                select(WebhookInbox.id)
                .join(Payment, func.coalesce(Payment.combined_reference,Payment.reference) == WebhookInbox.reference)
                .where(Payment.order_id == Order.id, WebhookInbox.status.in_(("pending", "processing", "retry")))
                .exists()
            )
    candidates = select(Order).where(
        Order.status == "pending", Order.quote_expires_at <= now, *(~rule for rule in blocked)
    )
    orders = (await session.scalars(
        candidates.order_by(Order.quote_expires_at, Order.id).limit(100).with_for_update(skip_locked=True)
    )).all()
    count = 0
    for order in orders:
        if blocked and not await session.scalar(candidates.with_only_columns(Order.id).where(Order.id == order.id)):
            continue
        items = (
            await session.scalars(
                select(OrderItem)
                .where(OrderItem.order_id == order.id)
                .order_by(OrderItem.variant_id)
                .with_for_update()
            )
        ).all()
        for item in items:
            if item.reservation_status == "reserved":
                variant = await session.scalar(
                    select(ProductVariant)
                    .where(ProductVariant.id == item.variant_id)
                    .with_for_update()
                    .execution_options(populate_existing=True)
                )
                variant.stock_quantity += item.quantity
                item.reservation_status = "released"
        order.status = "expired"
        order.expired_at = now
        order.version += 1
        await record_audit(
            session,
            actor_type="system",
            action="orders.expire",
            entity_type="orders",
            entity_id=str(order.id),
            new_values={"status": "expired"},
        )
        count += 1
    await session.commit()
    return count


async def track_order(session: AsyncSession, reference: str, phone: str) -> dict:
    try:
        phone = normalize_phone(phone)
    except ValueError as exc:
        raise ResourceNotFoundError("Order not found") from exc
    order = await session.scalar(
        select(Order).where(
            Order.reference == reference.upper(), Order.customer_phone == phone
        )
    )
    if order is None:
        raise ResourceNotFoundError("Order not found")
    items = (
        await session.scalars(select(OrderItem).where(OrderItem.order_id == order.id))
    ).all()
    batch = (
        await session.get(ProcurementBatch, order.batch_id) if order.batch_id else None
    )
    from app.modules.payments.service import credited_amount, outstanding_balance
    from app.modules.rollovers.models import OrderRollover

    credited = await credited_amount(session, order.id)
    proposal = await session.scalar(
        select(OrderRollover.id).where(
            OrderRollover.source_order_id == order.id,
            OrderRollover.status == "pending",
            OrderRollover.expires_at > datetime.now(UTC),
        )
    )
    return {
        "reference": order.reference,
        "status": order.status,
        "purchase_type": order.purchase_type,
        "batch": {
            "reference": batch.reference,
            "shipping_method": batch.shipping_method,
            "estimated_arrival_at": batch.estimated_arrival_at,
        }
        if batch
        else None,
        "fulfilment_method": order.fulfilment_method,
        "currency": order.currency,
        "subtotal": money(order.subtotal),
        "shipping_total": money(order.shipping_total),
        "total_amount": money(order.total_amount),
        "required_initial_payment": money(
            (order.total_amount * order.required_deposit_percentage / 100).quantize(
                Decimal("0.01"), rounding=ROUND_CEILING
            )
        ),
        "paid_amount": money(credited),
        "outstanding_balance": money(outstanding_balance(order.total_amount, credited)),
        "rollover_available": proposal is not None,
        "items": [
            {
                "product_name": item.product_name,
                "variant_name": item.variant_name,
                "variant_attributes": item.variant_attributes,
                "sku": item.sku,
                "quantity": item.quantity,
                "unit_price": money(item.unit_price),
                "unit_shipping_fee": money(item.unit_shipping_fee),
            }
            for item in items
        ],
    }


async def check_public_rate_limit(
    session: AsyncSession,
    *,
    action: str,
    ip: str,
    secret: str,
    limit: int,
    window_seconds: int,
) -> int:
    now = datetime.now(UTC)
    bucket = int(now.timestamp()) // window_seconds
    key = fingerprint([secret, action, ip, bucket])
    await session.execute(
        text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"),
        {"key": f"rate:{key}"},
    )
    record = await session.get(PublicRateLimit, key)
    end = datetime.fromtimestamp((bucket + 1) * window_seconds, UTC)
    if record is None:
        session.add(PublicRateLimit(key=key, request_count=1, expires_at=end))
        await session.commit()
        return 0
    if record.request_count >= limit:
        await session.commit()
        return max(1, int((end - now).total_seconds()) + 1)
    record.request_count += 1
    await session.commit()
    return 0


async def clean_expired_rate_limits(
    session: AsyncSession, *, now: datetime | None = None
) -> int:
    result = await session.execute(
        delete(PublicRateLimit).where(
            PublicRateLimit.expires_at < (now or datetime.now(UTC))
        )
    )
    await session.commit()
    return result.rowcount
