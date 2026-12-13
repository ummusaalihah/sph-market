# ruff: noqa: B008
from datetime import UTC, datetime
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import get_db
from app.modules.catalogue.router import staff_permission
from app.modules.catalogue.service import get_required, mutate
from app.modules.identity.dependencies import require_permission
from app.modules.identity.models import User
from app.modules.procurement.models import MoqCampaign, ProcurementBatch
from app.modules.procurement.service import (
    cancel_batch,
    cancel_campaign,
    close_batch,
    open_batch,
)

router = APIRouter(tags=["procurement"])


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid")


class BatchCreate(Input):
    reference: str = Field(min_length=1, max_length=50)
    name: str = Field(min_length=1, max_length=150)
    shipping_method: str = Field(pattern="^(air|sea)$")
    closes_at: AwareDatetime
    estimated_arrival_at: AwareDatetime | None = None
    description: str | None = None


class BatchPatch(Input):
    name: str | None = Field(default=None, min_length=1, max_length=150)
    description: str | None = None
    closes_at: AwareDatetime | None = None
    estimated_arrival_at: AwareDatetime | None = None


class CampaignCreate(Input):
    batch_id: UUID
    name: str = Field(min_length=1, max_length=150)
    min_quantity: int = Field(gt=0)
    description: str | None = None
    terms: str | None = None


class CampaignPatch(Input):
    name: str | None = Field(default=None, min_length=1, max_length=150)
    min_quantity: int | None = Field(default=None, gt=0)
    description: str | None = None
    terms: str | None = None


class Cancellation(Input):
    reason: str = Field(min_length=1)


def output(value):
    return {
        column.key: getattr(value, column.key) for column in value.__table__.columns
    }


@router.get("/admin/batches")
async def batches(
    session: AsyncSession = Depends(get_db),
    user: User = Depends(staff_permission("batches.read")),
):
    return [
        output(row)
        for row in (
            await session.scalars(
                select(ProcurementBatch).order_by(ProcurementBatch.closes_at)
            )
        ).all()
    ]


@router.get("/admin/batches/{identifier}")
async def batch(
    identifier: UUID,
    session: AsyncSession = Depends(get_db),
    user: User = Depends(staff_permission("batches.read")),
):
    return output(await get_required(session, ProcurementBatch, identifier))


@router.post("/admin/batches", status_code=201)
async def add_batch(
    payload: BatchCreate,
    request: Request,
    session: AsyncSession = Depends(get_db),
    user: User = Depends(staff_permission("batches.create")),
):
    if payload.closes_at <= datetime.now(UTC):
        raise HTTPException(422)
    return output(
        await mutate(
            session,
            ProcurementBatch,
            {**payload.model_dump(), "created_by": user.id},
            user_id=user.id,
            action="batches.create",
            request_id=request.state.request_id,
        )
    )


@router.patch("/admin/batches/{identifier}")
async def edit_batch(
    identifier: UUID,
    payload: BatchPatch,
    request: Request,
    session: AsyncSession = Depends(get_db),
    user: User = Depends(staff_permission("batches.update")),
):
    batch = await get_required(session, ProcurementBatch, identifier)
    if (
        batch.status != "draft"
        or payload.closes_at is not None
        and payload.closes_at <= datetime.now(UTC)
    ):
        raise HTTPException(409)
    return output(
        await mutate(
            session,
            ProcurementBatch,
            payload.model_dump(exclude_unset=True),
            user_id=user.id,
            action="batches.update",
            identifier=identifier,
            request_id=request.state.request_id,
        )
    )


@router.post("/admin/batches/{identifier}/open")
async def open_batch_route(
    identifier: UUID,
    session: AsyncSession = Depends(get_db),
    user: User = Depends(staff_permission("batches.open")),
):
    try:
        return output(await open_batch(session, identifier, user.id))
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc


@router.post("/admin/batches/{identifier}/close")
async def close_batch_route(
    identifier: UUID,
    session: AsyncSession = Depends(get_db),
    user: User = Depends(staff_permission("batches.close")),
):
    try:
        return output(await close_batch(session, identifier, user.id))
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc


@router.get("/admin/moq-campaigns")
async def campaigns(
    session: AsyncSession = Depends(get_db),
    user: User = Depends(staff_permission("moq_campaigns.read")),
):
    return [
        output(row)
        for row in (
            await session.scalars(select(MoqCampaign).order_by(MoqCampaign.created_at))
        ).all()
    ]


@router.get("/admin/moq-campaigns/{identifier}")
async def campaign(
    identifier: UUID,
    session: AsyncSession = Depends(get_db),
    user: User = Depends(staff_permission("moq_campaigns.read")),
):
    return output(await get_required(session, MoqCampaign, identifier))


@router.post("/admin/moq-campaigns", status_code=201)
async def add_campaign(
    payload: CampaignCreate,
    request: Request,
    session: AsyncSession = Depends(get_db),
    user: User = Depends(staff_permission("moq_campaigns.manage")),
):
    batch = await get_required(session, ProcurementBatch, payload.batch_id)
    if batch.status not in ("draft", "open") or batch.closes_at <= datetime.now(UTC):
        raise HTTPException(409)
    return output(
        await mutate(
            session,
            MoqCampaign,
            {**payload.model_dump(), "created_by": user.id},
            user_id=user.id,
            action="moq_campaigns.create",
            request_id=request.state.request_id,
        )
    )


@router.patch("/admin/moq-campaigns/{identifier}")
async def edit_campaign(
    identifier: UUID,
    payload: CampaignPatch,
    request: Request,
    session: AsyncSession = Depends(get_db),
    user: User = Depends(staff_permission("moq_campaigns.manage")),
):
    campaign = await get_required(session, MoqCampaign, identifier)
    if campaign.status != "draft":
        raise HTTPException(409)
    return output(
        await mutate(
            session,
            MoqCampaign,
            payload.model_dump(exclude_unset=True),
            user_id=user.id,
            action="moq_campaigns.update",
            identifier=identifier,
            request_id=request.state.request_id,
        )
    )


@router.post("/admin/moq-campaigns/{identifier}/open")
async def open_campaign(
    identifier: UUID,
    request: Request,
    session: AsyncSession = Depends(get_db),
    user: User = Depends(staff_permission("moq_campaigns.manage")),
):
    campaign = await get_required(session, MoqCampaign, identifier)
    batch = await get_required(session, ProcurementBatch, campaign.batch_id)
    if (
        campaign.status != "draft"
        or batch.status != "open"
        or batch.closes_at <= datetime.now(UTC)
    ):
        raise HTTPException(409)
    return output(
        await mutate(
            session,
            MoqCampaign,
            {"status": "open", "version": campaign.version + 1},
            user_id=user.id,
            action="moq_campaigns.open",
            identifier=identifier,
            request_id=request.state.request_id,
        )
    )


@router.post("/admin/batches/{identifier}/cancel")
async def cancel_batch_route(
    identifier: UUID,
    payload: Cancellation,
    session: AsyncSession = Depends(get_db),
    user: User = Depends(require_permission("batches.cancel")),
):
    try:
        return output(await cancel_batch(session, identifier, payload.reason, user.id))
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc


@router.post("/admin/moq-campaigns/{identifier}/cancel")
async def cancel_campaign_route(
    identifier: UUID,
    payload: Cancellation,
    session: AsyncSession = Depends(get_db),
    user: User = Depends(require_permission("moq_campaigns.cancel")),
):
    try:
        return output(
            await cancel_campaign(session, identifier, payload.reason, user.id)
        )
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc
