# ruff: noqa: B008
from uuid import UUID

from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import get_db
from app.modules.catalogue.models import Product, ProductVariant
from app.modules.catalogue.router import staff_permission
from app.modules.identity.models import User
from app.modules.inventory.models import IncomingStock
from app.modules.inventory.service import (
    adjust_stock,
    cancel_incoming,
    create_incoming,
    receive_incoming,
    update_incoming,
)
from app.modules.orders.models import OrderItem
from app.modules.procurement.models import ProcurementBatch

router = APIRouter(prefix="/admin/inventory", tags=["inventory"])


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Adjustment(Input):
    quantity_change: int
    reason: str = Field(min_length=1)


class IncomingCreate(Input):
    variant_id: UUID
    batch_id: UUID
    expected_quantity: int = Field(gt=0)


class IncomingPatch(Input):
    expected_quantity: int = Field(gt=0)


class Receipt(Input):
    received_quantity: int = Field(ge=0)
    finalize: bool = False


class Cancellation(Input):
    reason: str = Field(min_length=1)


def output(obj):
    return {column.key: getattr(obj, column.key) for column in obj.__table__.columns}


@router.get("/incoming")
async def list_incoming(
    session: AsyncSession = Depends(get_db),
    user: User = Depends(staff_permission("inventory.read")),
):
    rows = (
        await session.execute(
            select(IncomingStock, ProductVariant, Product, ProcurementBatch)
            .join(ProductVariant, ProductVariant.id == IncomingStock.variant_id)
            .join(Product, Product.id == ProductVariant.product_id)
            .join(ProcurementBatch, ProcurementBatch.id == IncomingStock.batch_id)
            .order_by(IncomingStock.created_at.desc())
        )
    ).all()
    return [
        {
            **output(row),
            "product_name": product.name,
            "variant_name": variant.name,
            "sku": variant.sku,
            "batch_reference": batch.reference,
            "batch_name": batch.name,
        }
        for row, variant, product, batch in rows
    ]


@router.post("/incoming", status_code=201)
async def add_incoming(
    payload: IncomingCreate,
    session: AsyncSession = Depends(get_db),
    user: User = Depends(staff_permission("incoming_stock.create")),
):
    try:
        return output(
            await create_incoming(
                session,
                payload.variant_id,
                payload.batch_id,
                payload.expected_quantity,
                user.id,
            )
        )
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@router.patch("/incoming/{identifier}")
async def edit_incoming(
    identifier: UUID,
    payload: IncomingPatch,
    session: AsyncSession = Depends(get_db),
    user: User = Depends(staff_permission("incoming_stock.update")),
):
    try:
        return output(
            await update_incoming(
                session, identifier, payload.expected_quantity, user.id
            )
        )
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc


@router.post("/incoming/{identifier}/receive")
async def receive(
    identifier: UUID,
    payload: Receipt,
    session: AsyncSession = Depends(get_db),
    user: User = Depends(staff_permission("incoming_stock.receive")),
):
    try:
        return output(
            await receive_incoming(
                session,
                identifier,
                payload.received_quantity,
                payload.finalize,
                user.id,
            )
        )
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc


@router.post("/incoming/{identifier}/cancel")
async def cancel(
    identifier: UUID,
    payload: Cancellation,
    session: AsyncSession = Depends(get_db),
    user: User = Depends(staff_permission("incoming_stock.cancel")),
):
    try:
        return output(
            await cancel_incoming(session, identifier, payload.reason, user.id)
        )
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc


@router.get("")
async def list_inventory(
    session: AsyncSession = Depends(get_db),
    user: User = Depends(staff_permission("inventory.read")),
):
    reserved = (
        select(OrderItem.variant_id, func.sum(OrderItem.quantity).label("quantity"))
        .where(OrderItem.reservation_status == "reserved")
        .group_by(OrderItem.variant_id)
        .subquery()
    )
    rows = (
        await session.execute(
            select(ProductVariant, Product, func.coalesce(reserved.c.quantity, 0))
            .join(Product, Product.id == ProductVariant.product_id)
            .outerjoin(reserved, reserved.c.variant_id == ProductVariant.id)
            .order_by(Product.name, ProductVariant.name, ProductVariant.id)
        )
    ).all()
    return [
        {
            "variant_id": variant.id,
            "product_name": product.name,
            "variant_name": variant.name,
            "sku": variant.sku,
            "is_active": variant.is_active,
            "available_quantity": variant.stock_quantity,
            "reserved_quantity": int(reserved_quantity),
        }
        for variant, product, reserved_quantity in rows
    ]


@router.get("/{variant_id}")
async def inventory(
    variant_id: UUID,
    session: AsyncSession = Depends(get_db),
    user: User = Depends(staff_permission("inventory.read")),
):
    variant = await session.get(ProductVariant, variant_id)
    if variant is None:
        raise HTTPException(404)
    incoming = (
        await session.scalars(
            select(IncomingStock).where(
                IncomingStock.variant_id == variant_id,
                IncomingStock.status.in_(("expected", "partially_received")),
            )
        )
    ).all()
    reserved_quantity = await session.scalar(
        select(func.coalesce(func.sum(OrderItem.quantity), 0)).where(
            OrderItem.variant_id == variant_id,
            OrderItem.reservation_status == "reserved",
        )
    )
    product = await session.get(Product, variant.product_id)
    return {
        "variant_id": variant_id,
        "product_name": product.name,
        "variant_name": variant.name,
        "sku": variant.sku,
        "available_quantity": variant.stock_quantity,
        "reserved_quantity": int(reserved_quantity or 0),
        "incoming_quantity": sum(
            row.expected_quantity - row.received_quantity for row in incoming
        ),
    }


@router.post("/{variant_id}/adjustments")
async def adjust(
    variant_id: UUID,
    payload: Adjustment,
    idempotency_key: str = Header(alias="Idempotency-Key"),
    session: AsyncSession = Depends(get_db),
    user: User = Depends(staff_permission("inventory.adjust")),
):
    try:
        return {
            "variant_id": variant_id,
            "available_quantity": await adjust_stock(
                session,
                variant_id,
                payload.quantity_change,
                payload.reason,
                idempotency_key,
                user.id,
            ),
        }
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc
