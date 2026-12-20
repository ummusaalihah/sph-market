# ruff: noqa: B008
import secrets
from datetime import UTC, datetime
from decimal import Decimal
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import get_db
from app.modules.catalogue.models import Product, ProductVariant
from app.modules.catalogue.router import staff_permission
from app.modules.catalogue.service import get_required, mutate
from app.modules.identity.dependencies import require_permission
from app.modules.identity.models import User
from app.modules.offers.models import PurchaseOffer
from app.modules.orders.models import Order
from app.modules.procurement import planning
from app.modules.procurement.models import (
    MoqCampaign,
    ProcurementBatch,
    ProcurementLine,
    ProcurementReceipt,
)
from app.modules.procurement.service import (
    campaign_progress,
    cancel_batch,
    cancel_campaign,
    close_batch,
    open_batch,
    procure_batch,
    record_arrival,
    ship_batch,
)

router = APIRouter(tags=["procurement"])


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid")


class BatchCreate(Input):
    reference: str | None = Field(default=None, min_length=1, max_length=50)
    name: str = Field(min_length=1, max_length=150)
    shipping_method: str = Field(pattern="^(air|sea)$")
    closes_at: AwareDatetime
    estimated_arrival_at: AwareDatetime | None = None
    description: str | None = None


class BatchPatch(Input):
    version: int | None = None
    shipping_method: Literal["air", "sea"] | None = None
    name: str | None = Field(default=None, min_length=1, max_length=150)
    description: str | None = None
    closes_at: AwareDatetime | None = None
    estimated_arrival_at: AwareDatetime | None = None


class CampaignCreate(Input):
    batch_id: UUID
    name: str = Field(min_length=1, max_length=150)
    min_quantity: int = Field(gt=0)
    qualification_mode: str = Field(default="pooled", pattern="^(pooled|single_buyer)$")
    description: str | None = None
    terms: str | None = None


class CampaignPatch(Input):
    version: int | None = None
    name: str | None = Field(default=None, min_length=1, max_length=150)
    min_quantity: int | None = Field(default=None, gt=0)
    qualification_mode: str | None = Field(
        default=None, pattern="^(pooled|single_buyer)$"
    )
    description: str | None = None
    terms: str | None = None


class Cancellation(Input):
    reason: str = Field(min_length=1)


class ShipRequest(Input):
    estimated_arrival_at: AwareDatetime | None = None


class ArrivalLine(Input):
    variant_id: UUID
    cumulative_quantity: int = Field(ge=0)


class ArrivalRequest(Input):
    receipts: list[ArrivalLine] = Field(min_length=1)


def output(value):
    return {
        column.key: getattr(value, column.key) for column in value.__table__.columns
    }


@router.get("/admin/batches")
async def batches(
    session: AsyncSession = Depends(get_db),
    user: User = Depends(staff_permission("batches.read")),
):
    metrics = await planning.batch_metrics(session)
    return [
        {**output(row), **metrics.get(row.id, {})}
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
    if (
        payload.estimated_arrival_at
        and payload.estimated_arrival_at <= payload.closes_at
    ):
        raise HTTPException(422, "Estimated arrival must follow closing")
    return output(
        await mutate(
            session,
            ProcurementBatch,
            {
                **payload.model_dump(),
                "reference": payload.reference or "B-" + secrets.token_hex(8).upper(),
                "created_by": user.id,
            },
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
    return output(
        await planning.change_batch(
            session, user, identifier, payload.model_dump(exclude_unset=True)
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
    rows = (
        await session.scalars(select(MoqCampaign).order_by(MoqCampaign.created_at))
    ).all()
    return [{**output(row), **await campaign_progress(session, row)} for row in rows]


@router.get("/admin/moq-campaigns/{identifier}")
async def campaign(
    identifier: UUID,
    session: AsyncSession = Depends(get_db),
    user: User = Depends(staff_permission("moq_campaigns.read")),
):
    row = await get_required(session, MoqCampaign, identifier)
    return {
        **output(row),
        "terms_locked": await planning.terms_locked(session, identifier),
        **await campaign_progress(session, row),
    }


@router.post("/admin/moq-campaigns", status_code=201)
async def add_campaign(
    payload: CampaignCreate,
    request: Request,
    session: AsyncSession = Depends(get_db),
    user: User = Depends(staff_permission("moq_campaigns.manage")),
):
    batch = await session.scalar(
        select(ProcurementBatch)
        .where(ProcurementBatch.id == payload.batch_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if batch is None:
        raise HTTPException(404)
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
    return output(
        await planning.change_campaign(
            session, user, identifier, payload.model_dump(exclude_unset=True)
        )
    )


@router.post("/admin/moq-campaigns/{identifier}/open")
async def open_campaign(
    identifier: UUID,
    request: Request,
    session: AsyncSession = Depends(get_db),
    user: User = Depends(staff_permission("moq_campaigns.manage")),
):
    parent_id = await session.scalar(
        select(MoqCampaign.batch_id).where(MoqCampaign.id == identifier)
    )
    if parent_id is None:
        raise HTTPException(404)
    batch = await session.scalar(
        select(ProcurementBatch)
        .where(ProcurementBatch.id == parent_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    campaign = await session.scalar(
        select(MoqCampaign)
        .where(MoqCampaign.id == identifier)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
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


@router.get("/admin/batches/{identifier}/orders")
async def batch_orders(
    identifier: UUID,
    session: AsyncSession = Depends(get_db),
    user: User = Depends(staff_permission("batches.read")),
):
    await get_required(session, ProcurementBatch, identifier)
    rows = (
        await session.execute(
            select(
                Order.id,
                Order.reference,
                Order.status,
                Order.purchase_type,
                Order.procurement_qualified_at,
            )
            .where(Order.batch_id == identifier)
            .order_by(Order.created_at, Order.id)
        )
    ).all()
    return [
        {
            "id": row.id,
            "reference": row.reference,
            "status": row.status,
            "purchase_type": row.purchase_type,
            "procurement_qualified_at": row.procurement_qualified_at,
        }
        for row in rows
    ]


@router.get("/admin/batches/{identifier}/items")
async def batch_items(
    identifier: UUID,
    session: AsyncSession = Depends(get_db),
    user: User = Depends(staff_permission("batches.read")),
):
    batch = await get_required(session, ProcurementBatch, identifier)
    lines = (
        await session.scalars(
            select(ProcurementLine)
            .where(ProcurementLine.batch_id == identifier)
            .order_by(ProcurementLine.variant_id, ProcurementLine.offer_id)
        )
    ).all()
    receipts = (
        await session.scalars(
            select(ProcurementReceipt).where(ProcurementReceipt.batch_id == identifier)
        )
    ).all()
    received = {row.variant_id: row for row in receipts}
    names = (
        {
            variant_id: (product_name, variant_name, sku)
            for variant_id, product_name, variant_name, sku in (
                await session.execute(
                    select(
                        ProductVariant.id,
                        Product.name,
                        ProductVariant.name,
                        ProductVariant.sku,
                    )
                    .join(Product, Product.id == ProductVariant.product_id)
                    .where(ProductVariant.id.in_([line.variant_id for line in lines]))
                )
            ).all()
        }
        if lines
        else {}
    )
    return {
        "batch_id": identifier,
        "shipping_method": batch.shipping_method,
        "status": batch.status,
        "items": [
            {
                "variant_id": line.variant_id,
                "product_name": names.get(
                    line.variant_id, ("Unknown product", "Unknown variant", "")
                )[0],
                "variant_name": names.get(
                    line.variant_id, ("Unknown product", "Unknown variant", "")
                )[1],
                "sku": names.get(
                    line.variant_id, ("Unknown product", "Unknown variant", "")
                )[2],
                "offer_id": line.offer_id,
                "campaign_id": line.campaign_id,
                "quantity": line.quantity,
                "received_quantity": received[line.variant_id].received_quantity
                if line.variant_id in received
                else 0,
                "shortage_quantity": max(
                    0,
                    received[line.variant_id].required_quantity
                    - received[line.variant_id].received_quantity,
                )
                if line.variant_id in received
                else line.quantity,
                "requires_review": received[line.variant_id].requires_review
                if line.variant_id in received
                else False,
            }
            for line in lines
        ],
    }


@router.get("/admin/batches/{identifier}/offers")
async def batch_offers(
    identifier: UUID,
    session: AsyncSession = Depends(get_db),
    user: User = Depends(staff_permission("batches.read")),
):
    await get_required(session, ProcurementBatch, identifier)
    rows = (
        await session.execute(
            select(PurchaseOffer, ProductVariant, Product, MoqCampaign)
            .join(ProductVariant, ProductVariant.id == PurchaseOffer.variant_id)
            .join(Product, Product.id == ProductVariant.product_id)
            .outerjoin(MoqCampaign, MoqCampaign.id == PurchaseOffer.moq_campaign_id)
            .where(
                PurchaseOffer.batch_id == identifier, PurchaseOffer.deleted_at.is_(None)
            )
            .order_by(
                Product.name,
                ProductVariant.name,
                PurchaseOffer.purchase_type,
                PurchaseOffer.id,
            )
        )
    ).all()
    return [
        {
            "offer_id": offer.id,
            "product_id": product.id,
            "product_name": product.name,
            "variant_id": variant.id,
            "variant_name": variant.name,
            "sku": variant.sku,
            "purchase_type": offer.purchase_type,
            "campaign_name": campaign.name if campaign else None,
            "min_order_quantity": offer.min_order_quantity,
            "selling_price": str(offer.selling_price),
            "is_active": offer.is_active,
        }
        for offer, variant, product, campaign in rows
    ]


@router.get("/admin/moq-campaigns/{identifier}/orders")
async def campaign_orders(
    identifier: UUID,
    session: AsyncSession = Depends(get_db),
    user: User = Depends(staff_permission("moq_campaigns.read")),
):
    await get_required(session, MoqCampaign, identifier)
    rows = (
        await session.execute(
            select(
                Order.id, Order.reference, Order.status, Order.procurement_qualified_at
            )
            .where(Order.moq_campaign_id == identifier)
            .order_by(Order.created_at, Order.id)
        )
    ).all()
    return [
        {
            "id": row.id,
            "reference": row.reference,
            "status": row.status,
            "procurement_qualified_at": row.procurement_qualified_at,
        }
        for row in rows
    ]


@router.post("/admin/batches/{identifier}/procure")
async def procure_batch_route(
    identifier: UUID,
    session: AsyncSession = Depends(get_db),
    user: User = Depends(staff_permission("batches.procure")),
):
    try:
        return output(await procure_batch(session, identifier, user.id))
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc


@router.post("/admin/batches/{identifier}/ship")
async def ship_batch_route(
    identifier: UUID,
    payload: ShipRequest | None = None,
    session: AsyncSession = Depends(get_db),
    user: User = Depends(staff_permission("batches.ship")),
):
    try:
        return output(
            await ship_batch(
                session,
                identifier,
                user.id,
                payload.estimated_arrival_at if payload else None,
            )
        )
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc


@router.post("/admin/batches/{identifier}/arrive")
async def arrive_batch_route(
    identifier: UUID,
    payload: ArrivalRequest,
    session: AsyncSession = Depends(get_db),
    user: User = Depends(staff_permission("batches.arrive")),
):
    cumulative = {
        line.variant_id: line.cumulative_quantity for line in payload.receipts
    }
    if len(cumulative) != len(payload.receipts):
        raise HTTPException(422, "Duplicate receipt variant")
    try:
        return output(await record_arrival(session, identifier, cumulative, user.id))
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc


class SelectedOffer(Input):
    id: UUID
    stamp: str = Field(pattern="^[a-f0-9]{64}$")
    shipping: Decimal | None = Field(
        default=None, ge=0, max_digits=14, decimal_places=2
    )
    price: Decimal | None = Field(default=None, gt=0, max_digits=14, decimal_places=2)


class Selection(Input):
    version: int
    offers: list[SelectedOffer] = Field(min_length=1)
    campaign_versions: dict[UUID, int] = Field(default_factory=dict)


class CopyGroup(Input):
    id: UUID
    version: int
    name: str = Field(min_length=1, max_length=150, pattern=r"\S")
    mode: Literal["pooled", "single_buyer"]
    minimum: int = Field(gt=0, le=2147483647)
    terms: str | None = None
    reviewed: bool = False


class CopyBatch(Input):
    key: UUID
    version: int
    name: str = Field(min_length=1, max_length=150, pattern=r"\S")
    description: str | None = None
    shipping_method: Literal["air", "sea"]
    closes_at: AwareDatetime
    estimated_arrival_at: AwareDatetime | None = None
    pricing: Literal["retain", "fx", "manual"]
    offers: list[SelectedOffer]
    campaigns: list[CopyGroup]


@router.get("/admin/batch-variants")
async def search_variants(
    q: str = "",
    products: list[UUID] | None = Query(None),
    offset: int = Query(0, ge=0),
    session=Depends(get_db),
    user=Depends(staff_permission("offers.create")),
):
    planning.require(user, "products.read", "batches.read")
    return await planning.search_variants(session, q, products, offset)


@router.get("/admin/batches/{identifier}/plan")
async def batch_plan(
    identifier: UUID,
    session=Depends(get_db),
    user=Depends(staff_permission("batches.read")),
):
    planning.require(user, "offers.read", "moq_campaigns.read")
    return await planning.plan(
        session,
        identifier,
        approver=user.role.name == "owner"
        and any(p.code == "pricing.approve" for p in user.role.permissions),
    )


@router.post("/admin/batches/{identifier}/duplicate", status_code=201)
async def duplicate_batch(
    identifier: UUID,
    payload: CopyBatch,
    session=Depends(get_db),
    user=Depends(staff_permission("batches.create")),
):
    return output(await planning.duplicate(session, user, identifier, payload))


@router.post("/admin/batches/{identifier}/launch")
async def launch(
    identifier: UUID,
    payload: Selection,
    session=Depends(get_db),
    user=Depends(staff_permission("offers.activate")),
):
    planning.require(user, "batches.read", "offers.read")
    return output(await planning.apply_selection(session, user, identifier, payload))


@router.post("/admin/batches/{identifier}/prices")
async def batch_prices(
    identifier: UUID,
    payload: Selection,
    session=Depends(get_db),
    user=Depends(require_permission("pricing.update")),
):
    return output(
        await planning.apply_selection(session, user, identifier, payload, pricing=True)
    )


@router.get("/admin/batches/{identifier}/activity")
async def batch_activity(
    identifier: UUID,
    session=Depends(get_db),
    user=Depends(require_permission("audit_logs.read")),
):
    planning.require(user, "batches.read")
    return await planning.activity(session, identifier)
