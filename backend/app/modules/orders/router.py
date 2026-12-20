# ruff: noqa: B008
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import ResourceNotFoundError
from app.db.session import get_db
from app.modules.catalogue.router import staff_permission
from app.modules.identity.models import User
from app.modules.orders.cancellation import cancel_order
from app.modules.orders.fulfilment import (
    change_fulfilment_method,
    complete_order,
    mark_order_ready,
)
from app.modules.orders.models import Order, OrderItem
from app.modules.orders.schemas import OrderRequest, QuoteRequest
from app.modules.orders.service import (
    check_public_rate_limit,
    create_orders,
    make_quote,
    money,
    track_order,
)
from app.modules.orders.worklist import order_set, worklist
from app.modules.settings.service import get_settings

router = APIRouter(tags=["orders"])


class TrackRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    reference: str = Field(min_length=32, max_length=32)
    phone_number: str = Field(min_length=8, max_length=32)


class VersionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    expected_version: int | None = Field(default=None, ge=1)


class CancelRequest(VersionRequest):
    reason: str = Field(min_length=3, max_length=2000)
    initiator: Literal["customer", "business"]


class FulfilmentMethodRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    fulfilment_method: Literal["pickup", "delivery"]
    expected_version: int | None = Field(default=None, ge=1)


class BulkLine(BaseModel):
    id: UUID
    expected_version: int = Field(ge=1)


class BulkStatus(BaseModel):
    model_config = ConfigDict(extra="forbid")
    target_status: Literal["ready", "completed"]
    items: list[BulkLine] = Field(min_length=1, max_length=100)


async def enforce_limit(request: Request, session: AsyncSession, action: str) -> None:
    settings = request.app.state.settings
    limit = (
        settings.quote_rate_limit_per_minute
        if action == "quote"
        else settings.tracking_rate_limit_per_15_minutes
    )
    if limit <= 0:
        raise RuntimeError("Public rate limits must be positive")
    retry = await check_public_rate_limit(
        session,
        action=action,
        ip=request.client.host if request.client else "unknown",
        secret=settings.jwt_secret,
        limit=limit,
        window_seconds=60 if action == "quote" else 900,
    )
    if retry:
        raise HTTPException(status_code=429, headers={"Retry-After": str(retry)})


@router.post("/checkout/quote")
async def quote(
    payload: QuoteRequest, request: Request, session: AsyncSession = Depends(get_db)
):
    await enforce_limit(request, session, "quote")
    return await make_quote(session, payload, request.app.state.settings.jwt_secret)


@router.post("/checkout/orders", status_code=201)
async def checkout_orders(
    payload: OrderRequest, request: Request, session: AsyncSession = Depends(get_db)
):
    return await create_orders(
        session,
        payload,
        request.app.state.settings.jwt_secret,
        checkout_config=request.app.state.settings,
    )


@router.post("/orders/track")
async def track(
    payload: TrackRequest, request: Request, session: AsyncSession = Depends(get_db)
):
    await enforce_limit(request, session, "track")
    return await track_order(session, payload.reference, payload.phone_number)


@router.post("/admin/orders", status_code=201)
async def assisted_order(
    payload: OrderRequest,
    request: Request,
    session: AsyncSession = Depends(get_db),
    user: User = Depends(staff_permission("orders.create")),
):
    return await create_orders(
        session,
        payload,
        request.app.state.settings.jwt_secret,
        source="manual",
        actor_id=user.id,
    )


@router.get("/admin/orders")
async def list_orders(
    orders=Depends(order_set),
    queue: str | None = None,
    group_by: str | None = None,
    limit: int = Query(20, ge=1, le=100),
    offset: int = Query(0, ge=0),
    session: AsyncSession = Depends(get_db),
    user: User = Depends(staff_permission("orders.read")),
):
    return await worklist(session, orders, queue, limit, offset, group_by)


@router.get("/admin/orders/{identifier}")
async def get_order(
    identifier: UUID,
    session: AsyncSession = Depends(get_db),
    user: User = Depends(staff_permission("orders.read")),
):
    order = await session.scalar(
        select(Order)
        .where(Order.id == identifier)
        .execution_options(populate_existing=True)
    )
    if order is None:
        raise ResourceNotFoundError()
    items = (
        await session.scalars(select(OrderItem).where(OrderItem.order_id == identifier))
    ).all()
    from app.modules.payments.service import credited_amount, outstanding_balance

    credited = await credited_amount(session, order.id)
    return {
        "id": order.id,
        "reference": order.reference,
        "customer_id": order.customer_id,
        "customer_name": order.customer_name,
        "customer_phone": order.customer_phone,
        "customer_email": order.customer_email,
        "status": order.status,
        "purchase_type": order.purchase_type,
        "source": order.source,
        "batch_id": order.batch_id,
        "moq_campaign_id": order.moq_campaign_id,
        "fulfilment_method": order.fulfilment_method,
        "subtotal": money(order.subtotal),
        "shipping_total": money(order.shipping_total),
        "total_amount": money(order.total_amount),
        "currency": order.currency,
        "paid_amount": money(credited),
        "outstanding_balance": money(outstanding_balance(order.total_amount, credited)),
        "required_deposit_percentage": money(order.required_deposit_percentage),
        "refund_percentage": money(order.refund_percentage),
        "quote_expires_at": order.quote_expires_at,
        "items": [
            {
                "id": item.id,
                "product_name": item.product_name,
                "variant_name": item.variant_name,
                "variant_attributes": item.variant_attributes,
                "sku": item.sku,
                "quantity": item.quantity,
                "unit_price": money(item.unit_price),
                "unit_shipping_fee": money(item.unit_shipping_fee),
                "reservation_status": item.reservation_status,
            }
            for item in items
        ],
    }


@router.post("/admin/orders/{identifier}/cancel")
async def cancel(
    identifier: UUID,
    payload: CancelRequest,
    session: AsyncSession = Depends(get_db),
    user: User = Depends(staff_permission("orders.update")),
):
    can_cancel_paid = user.role.name == "owner" and any(
        permission.code == "orders.cancel.paid" for permission in user.role.permissions
    )
    order = await cancel_order(
        session,
        identifier,
        payload.reason,
        payload.initiator,
        user.id,
        is_owner=can_cancel_paid,
        expected_version=payload.expected_version,
    )
    return {
        "id": order.id,
        "status": order.status,
        "cancellation_reason": order.cancellation_reason,
        "cancellation_initiator": order.cancellation_initiator,
        "cancelled_at": order.cancelled_at,
    }


@router.post("/admin/orders/bulk-status")
async def bulk_status(
    payload: BulkStatus,
    session: AsyncSession = Depends(get_db),
    user: User = Depends(staff_permission("orders.fulfil")),
):
    results = []
    for item in payload.items:
        try:
            operation = (
                mark_order_ready if payload.target_status == "ready" else complete_order
            )
            order = await operation(session, item.id, user.id, item.expected_version)
            results.append(
                {"id": item.id, "status": order.status, "version": order.version}
            )
        except ValueError as exc:
            await session.rollback()
            results.append({"id": item.id, "error": str(exc)})
    return {"results": results}


@router.patch("/admin/orders/{identifier}/fulfilment")
async def change_fulfilment_route(
    identifier: UUID,
    payload: FulfilmentMethodRequest,
    session: AsyncSession = Depends(get_db),
    user: User = Depends(staff_permission("orders.update")),
):
    try:
        order = await change_fulfilment_method(
            session,
            identifier,
            payload.fulfilment_method,
            user.id,
            payload.expected_version,
        )
        return {
            "id": order.id,
            "fulfilment_method": order.fulfilment_method,
            "version": order.version,
        }
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc


@router.post("/admin/orders/{identifier}/ready")
async def ready_order_route(
    identifier: UUID,
    payload: VersionRequest | None = None,
    session: AsyncSession = Depends(get_db),
    user: User = Depends(staff_permission("orders.fulfil")),
):
    try:
        order = await mark_order_ready(
            session, identifier, user.id, payload.expected_version if payload else None
        )
        return {"id": order.id, "status": order.status, "version": order.version}
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc


@router.post("/admin/orders/{identifier}/complete")
async def complete_order_route(
    identifier: UUID,
    payload: VersionRequest | None = None,
    session: AsyncSession = Depends(get_db),
    user: User = Depends(staff_permission("orders.fulfil")),
):
    try:
        order = await complete_order(
            session, identifier, user.id, payload.expected_version if payload else None
        )
        return {"id": order.id, "status": order.status, "version": order.version}
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc


@router.get("/store/config")
async def store_configuration(request: Request, session: AsyncSession = Depends(get_db)):
    from app.modules.orders.store_config import PALETTES, documents

    config = request.app.state.settings
    docs = documents(config)
    enabled = config.app_env != "production" or docs["terms"]["published"]
    if not enabled:
        for doc in docs.values():
            doc["sections"] = []
    business = await get_settings(session)
    return {
        "whatsapp_number": business.whatsapp_number.removeprefix("+"),
        "whatsapp_bot_number": business.whatsapp_bot_number.removeprefix("+") or None,
        "support_email": business.support_email,
        "palette": PALETTES[config.storefront_palette],
        "documents": docs,
        "checkout_enabled": enabled,
    }
