# ruff: noqa: B008
from datetime import datetime
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import ResourceNotFoundError
from app.db.session import get_db
from app.modules.catalogue.router import staff_permission
from app.modules.identity.dependencies import require_permission
from app.modules.identity.models import User
from app.modules.orders.schemas import CheckoutItem
from app.modules.orders.service import check_public_rate_limit, money
from app.modules.rollovers.models import OrderRollover
from app.modules.rollovers.service import (
    cancel_rollover,
    complete_rollover,
    guest_rollover,
    lookup_rollover,
    propose_rollover,
)

router = APIRouter(tags=["rollovers"])


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Propose(Input):
    destination_campaign_id: UUID
    items: list[CheckoutItem] = Field(min_length=1, max_length=100)
    expires_at: datetime


class Proof(Input):
    source_reference: str = Field(min_length=32, max_length=32)
    phone_number: str = Field(min_length=8, max_length=32)


class Accept(Proof):
    proposal_fingerprint: str = Field(min_length=64, max_length=64)


class Cancel(Input):
    reason: str = Field(min_length=3, max_length=2000)


def present(row: OrderRollover, *, guest: bool = False) -> dict:
    result = {
        "id": row.id,
        "status": row.status,
        "destination_campaign_id": row.destination_campaign_id,
        "offered_total_amount": money(row.offered_total_amount),
        "offered_terms_snapshot": row.offered_terms_snapshot["group"],
        "financial_snapshot": row.offered_terms_snapshot.get("financial_snapshot"),
        "previous_terms_snapshot": row.previous_terms_snapshot,
        "proposal_fingerprint": row.proposal_fingerprint,
        "expires_at": row.expires_at,
        "accepted_at": row.accepted_at,
        "completed_at": row.completed_at,
    }
    if not guest:
        result.update(
            {
                "source_order_id": row.source_order_id,
                "destination_order_id": row.destination_order_id,
                "credit_amount": money(row.credit_amount),
                "payment_allocations": row.payment_allocations,
            }
        )
    return result


async def enforce_limit(request: Request, session: AsyncSession) -> None:
    config = request.app.state.settings
    retry = await check_public_rate_limit(
        session,
        action="rollover",
        ip=request.client.host if request.client else "unknown",
        secret=config.jwt_secret,
        limit=config.tracking_rate_limit_per_15_minutes,
        window_seconds=900,
    )
    if retry:
        raise HTTPException(status_code=429, headers={"Retry-After": str(retry)})


@router.get("/admin/rollovers")
async def list_rollovers(
    source_order_id: UUID | None = None,
    destination_campaign_id: UUID | None = None,
    status: str | None = None,
    limit: int = Query(20, ge=1, le=100),
    offset: int = Query(0, ge=0),
    session: AsyncSession = Depends(get_db),
    user: User = Depends(staff_permission("rollovers.read")),
):
    query = select(OrderRollover)
    if source_order_id:
        query = query.where(OrderRollover.source_order_id == source_order_id)
    if destination_campaign_id:
        query = query.where(
            OrderRollover.destination_campaign_id == destination_campaign_id
        )
    if status:
        query = query.where(OrderRollover.status == status)
    total = await session.scalar(select(func.count()).select_from(query.subquery()))
    rows = (
        await session.scalars(
            query.order_by(OrderRollover.created_at.desc(), OrderRollover.id)
            .limit(limit)
            .offset(offset)
        )
    ).all()
    return {
        "items": [present(row) for row in rows],
        "total": total,
        "limit": limit,
        "offset": offset,
    }


@router.get("/admin/rollovers/{identifier}")
async def get_rollover(
    identifier: UUID,
    session: AsyncSession = Depends(get_db),
    user: User = Depends(staff_permission("rollovers.read")),
):
    row = await session.get(OrderRollover, identifier)
    if row is None:
        raise ResourceNotFoundError("Rollover not found")
    return present(row)


@router.post("/admin/orders/{identifier}/rollovers", status_code=201)
async def propose(
    identifier: UUID,
    payload: Propose,
    session: AsyncSession = Depends(get_db),
    user: User = Depends(require_permission("rollovers.propose")),
):
    row = await propose_rollover(
        session,
        identifier,
        payload.destination_campaign_id,
        [item.model_dump(mode="json") for item in payload.items],
        payload.expires_at,
        user.id,
    )
    return present(row)


@router.post("/rollovers/lookup")
async def lookup(
    payload: Proof, request: Request, session: AsyncSession = Depends(get_db)
):
    await enforce_limit(request, session)
    return present(
        await lookup_rollover(session, payload.source_reference, payload.phone_number),
        guest=True,
    )


@router.post("/rollovers/{identifier}/accept")
async def accept(
    identifier: UUID,
    payload: Accept,
    request: Request,
    session: AsyncSession = Depends(get_db),
):
    await enforce_limit(request, session)
    return present(
        await guest_rollover(
            session,
            identifier,
            payload.source_reference,
            payload.phone_number,
            "accepted",
            payload.proposal_fingerprint,
        ),
        guest=True,
    )


@router.post("/rollovers/{identifier}/decline")
async def decline(
    identifier: UUID,
    payload: Proof,
    request: Request,
    session: AsyncSession = Depends(get_db),
):
    await enforce_limit(request, session)
    return present(
        await guest_rollover(
            session,
            identifier,
            payload.source_reference,
            payload.phone_number,
            "declined",
        ),
        guest=True,
    )


@router.post("/admin/rollovers/{identifier}/complete")
async def complete(
    identifier: UUID,
    session: AsyncSession = Depends(get_db),
    user: User = Depends(require_permission("rollovers.complete")),
):
    return present(await complete_rollover(session, identifier, user.id))


@router.post("/admin/rollovers/{identifier}/cancel")
async def cancel(
    identifier: UUID,
    payload: Cancel,
    session: AsyncSession = Depends(get_db),
    user: User = Depends(require_permission("rollovers.propose")),
):
    return present(await cancel_rollover(session, identifier, payload.reason, user.id))
