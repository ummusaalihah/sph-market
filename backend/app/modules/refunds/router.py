# ruff: noqa: B008
from decimal import Decimal
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import ResourceNotFoundError
from app.db.session import get_db
from app.modules.catalogue.router import staff_permission
from app.modules.identity.dependencies import require_permission
from app.modules.identity.models import User
from app.modules.orders.service import money
from app.modules.payments.router import provider_for
from app.modules.refunds.models import Refund, RefundTransaction
from app.modules.refunds.service import (
    apply_refund_result,
    approve_refund,
    preview_refund,
    queue_refund,
    refund_for_order,
    reject_refund,
    retry_refund_transaction,
)

router = APIRouter(tags=["refunds"])


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid")


class RequestRefund(Input):
    refund_type: Literal["cancellation", "moq_failure"]
    reason: str = Field(min_length=3, max_length=2000)
    expected_fingerprint: str | None = Field(default=None, pattern=r"^[a-f0-9]{64}$")


class ApproveRefund(Input):
    expected_amount: Decimal | None = Field(
        default=None, gt=0, max_digits=14, decimal_places=2
    )


class RejectRefund(Input):
    reason: str = Field(min_length=3, max_length=2000)


def present(refund: Refund) -> dict:
    return {
        "id": refund.id,
        "order_id": refund.order_id,
        "reference": refund.reference,
        "refund_type": refund.refund_type,
        "eligible_amount": money(refund.eligible_amount),
        "refund_percentage": money(refund.refund_percentage),
        "refund_amount": money(refund.refund_amount),
        "status": refund.status,
        "reason": refund.reason,
        "approved_at": refund.approved_at,
        "completed_at": refund.completed_at,
        "created_at": refund.created_at,
    }


@router.get("/admin/refunds")
async def list_refunds(
    status: str | None = None,
    order_id: UUID | None = None,
    limit: int = Query(20, ge=1, le=100),
    offset: int = Query(0, ge=0),
    session: AsyncSession = Depends(get_db),
    user: User = Depends(staff_permission("refunds.read")),
):
    query = select(Refund)
    if status:
        query = query.where(Refund.status == status)
    if order_id:
        query = query.where(Refund.order_id == order_id)
    total = await session.scalar(select(func.count()).select_from(query.subquery()))
    rows = (
        await session.scalars(
            query.order_by(Refund.created_at.desc(), Refund.id)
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


@router.get("/admin/refunds/{identifier}")
async def get_refund(
    identifier: UUID,
    session: AsyncSession = Depends(get_db),
    user: User = Depends(staff_permission("refunds.read")),
):
    refund = await session.get(Refund, identifier)
    if refund is None:
        raise ResourceNotFoundError("Refund not found")
    rows = (
        await session.scalars(
            select(RefundTransaction)
            .where(RefundTransaction.refund_id == identifier)
            .order_by(RefundTransaction.created_at, RefundTransaction.id)
        )
    ).all()
    result = present(refund)
    result["transactions"] = [
        {
            "id": row.id,
            "payment_id": row.payment_id,
            "reference": row.reference,
            "amount": money(row.amount),
            "status": row.status,
            "requires_review": row.requires_review,
            "verified_at": row.verified_at,
        }
        for row in rows
    ]
    if user.role.name == "owner":
        result["policy_snapshot"] = refund.policy_snapshot
        result["rejection_reason"] = refund.rejection_reason
    return result


@router.get("/admin/orders/{identifier}/refund-preview")
async def refund_preview(
    identifier: UUID,
    refund_type: Literal["cancellation", "moq_failure"],
    session: AsyncSession = Depends(get_db),
    user: User = Depends(staff_permission("refunds.request")),
):
    return await preview_refund(session, identifier, refund_type)


@router.post("/admin/orders/{identifier}/refunds", status_code=201)
async def request_refund(
    identifier: UUID,
    payload: RequestRefund,
    session: AsyncSession = Depends(get_db),
    user: User = Depends(staff_permission("refunds.request")),
):
    return present(
        await refund_for_order(
            session,
            identifier,
            payload.refund_type,
            payload.reason,
            user.id,
            expected_fingerprint=payload.expected_fingerprint,
        )
    )


@router.post("/admin/refunds/{identifier}/approve")
async def approve(
    identifier: UUID,
    payload: ApproveRefund,
    session: AsyncSession = Depends(get_db),
    user: User = Depends(require_permission("refunds.approve")),
):
    return present(
        await approve_refund(session, identifier, user.id, payload.expected_amount)
    )


@router.post("/admin/refunds/{identifier}/reject")
async def reject(
    identifier: UUID,
    payload: RejectRefund,
    session: AsyncSession = Depends(get_db),
    user: User = Depends(require_permission("refunds.approve")),
):
    return present(await reject_refund(session, identifier, user.id, payload.reason))


@router.post("/admin/refunds/{identifier}/process", status_code=202)
async def process(
    identifier: UUID,
    session: AsyncSession = Depends(get_db),
    user: User = Depends(require_permission("refunds.process")),
):
    return present(await queue_refund(session, identifier, user.id))


@router.post("/admin/refund-transactions/{identifier}/verify")
async def verify(
    identifier: UUID,
    request: Request,
    session: AsyncSession = Depends(get_db),
    user: User = Depends(require_permission("refunds.process")),
):
    row = await session.get(RefundTransaction, identifier)
    if row is None:
        raise ResourceNotFoundError("Refund transaction not found")
    reference = row.reference
    await session.rollback()
    proof = await provider_for(request).verify_refund(reference)
    row = await apply_refund_result(session, identifier, proof)
    return {"id": row.id, "status": row.status, "requires_review": row.requires_review}


@router.post("/admin/refund-transactions/{identifier}/retry", status_code=202)
async def retry(
    identifier: UUID,
    session: AsyncSession = Depends(get_db),
    user: User = Depends(require_permission("refunds.process")),
):
    row = await retry_refund_transaction(session, identifier, user.id)
    return {"id": row.id, "reference": row.reference, "status": row.status}
