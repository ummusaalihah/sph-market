# ruff: noqa: B008
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import ResourceNotFoundError
from app.db.session import get_db
from app.modules.catalogue.router import staff_permission
from app.modules.customers.models import Customer
from app.modules.customers.schemas import CustomerPatch
from app.modules.customers.service import update_customer
from app.modules.identity.models import User
from app.modules.orders.models import Order
from app.modules.orders.service import money

router = APIRouter(prefix="/customers", tags=["customers"])


def customer_output(customer: Customer) -> dict:
    return {
        "id": customer.id,
        "full_name": customer.full_name,
        "phone_number": customer.phone_number,
        "email": customer.email,
        "phone_verified_at": customer.phone_verified_at,
        "whatsapp_verified_at": customer.whatsapp_verified_at,
        "whatsapp_subscribed": customer.whatsapp_consent_at is not None,
        "created_at": customer.created_at,
        "updated_at": customer.updated_at,
    }


@router.get("")
async def list_customers(
    search: str | None = None,
    limit: int = Query(20, ge=1, le=100),
    offset: int = Query(0, ge=0),
    session: AsyncSession = Depends(get_db),
    user: User = Depends(staff_permission("customers.read")),
):
    query = select(Customer)
    if search:
        term = f"%{search.strip()}%"
        query = query.where(
            or_(
                Customer.full_name.ilike(term),
                Customer.phone_number.ilike(term),
                Customer.email.ilike(term),
            )
        )
    total = await session.scalar(select(func.count()).select_from(query.subquery()))
    rows = (
        await session.scalars(
            query.order_by(Customer.created_at.desc(), Customer.id)
            .limit(limit)
            .offset(offset)
        )
    ).all()
    return {
        "items": [customer_output(row) for row in rows],
        "total": total,
        "limit": limit,
        "offset": offset,
    }


@router.get("/{identifier}")
async def get_customer(
    identifier: UUID,
    session: AsyncSession = Depends(get_db),
    user: User = Depends(staff_permission("customers.read")),
):
    customer = await session.get(Customer, identifier)
    if customer is None:
        raise ResourceNotFoundError()
    return customer_output(customer)


@router.patch("/{identifier}")
async def patch_customer(
    identifier: UUID,
    payload: CustomerPatch,
    session: AsyncSession = Depends(get_db),
    user: User = Depends(staff_permission("customers.update")),
):
    try:
        return customer_output(
            await update_customer(session, identifier, payload, user.id)
        )
    except ValueError as exc:
        raise HTTPException(422) from exc


@router.get("/{identifier}/orders")
async def customer_orders(
    identifier: UUID,
    status: str | None = None,
    limit: int = Query(20, ge=1, le=100),
    offset: int = Query(0, ge=0),
    session: AsyncSession = Depends(get_db),
    user: User = Depends(staff_permission("customers.orders.read")),
):
    if await session.get(Customer, identifier) is None:
        raise ResourceNotFoundError()
    query = select(
        Order.id,
        Order.reference,
        Order.status,
        Order.total_amount,
        Order.created_at,
    ).where(Order.customer_id == identifier)
    if status:
        query = query.where(Order.status == status)
    total = await session.scalar(select(func.count()).select_from(query.subquery()))
    rows = (
        await session.execute(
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
                "total_amount": money(row.total_amount),
                "created_at": row.created_at,
            }
            for row in rows
        ],
        "total": total,
        "limit": limit,
        "offset": offset,
    }
