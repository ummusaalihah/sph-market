# ruff: noqa: B008
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import ResourceNotFoundError
from app.db.session import get_db
from app.modules.catalogue.router import staff_permission
from app.modules.identity.models import User
from app.modules.orders.models import Order, OrderItem
from app.modules.orders.schemas import OrderRequest, QuoteRequest
from app.modules.orders.service import (
    check_public_rate_limit,
    create_orders,
    make_quote,
    money,
    track_order,
)

router = APIRouter(tags=["orders"])


class TrackRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    reference: str = Field(min_length=32, max_length=32)
    phone_number: str = Field(min_length=8, max_length=32)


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
    return await create_orders(session, payload, request.app.state.settings.jwt_secret)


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
    search: str | None = None,
    status: str | None = None,
    batch_id: UUID | None = None,
    limit: int = Query(20, ge=1, le=100),
    offset: int = Query(0, ge=0),
    session: AsyncSession = Depends(get_db),
    user: User = Depends(staff_permission("orders.read")),
):
    query = select(Order)
    if search:
        term = f"%{search.strip()}%"
        query = query.where(
            or_(
                Order.reference.ilike(term),
                Order.customer_name.ilike(term),
                Order.customer_phone.ilike(term),
            )
        )
    if status:
        query = query.where(Order.status == status)
    if batch_id:
        query = query.where(Order.batch_id == batch_id)
    total = await session.scalar(select(func.count()).select_from(query.subquery()))
    rows = (
        await session.scalars(
            query.order_by(Order.created_at.desc(), Order.id)
            .limit(limit)
            .offset(offset)
        )
    ).all()
    return {
        "items": [
            {
                "id": row.id,
                "reference": row.reference,
                "status": row.status,
                "purchase_type": row.purchase_type,
                "total_amount": money(row.total_amount),
                "customer_name": row.customer_name,
                "created_at": row.created_at,
            }
            for row in rows
        ],
        "total": total,
        "limit": limit,
        "offset": offset,
    }


@router.get("/admin/orders/{identifier}")
async def get_order(
    identifier: UUID,
    session: AsyncSession = Depends(get_db),
    user: User = Depends(staff_permission("orders.read")),
):
    order = await session.get(Order, identifier)
    if order is None:
        raise ResourceNotFoundError()
    items = (
        await session.scalars(select(OrderItem).where(OrderItem.order_id == identifier))
    ).all()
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
