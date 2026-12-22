# ruff: noqa: B008
from decimal import Decimal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import get_db
from app.modules.audit.models import AuditLog
from app.modules.catalogue.models import ProductVariant
from app.modules.catalogue.router import staff_permission
from app.modules.catalogue.service import mutate
from app.modules.identity.dependencies import current_user, require_permission
from app.modules.identity.models import User
from app.modules.offers.models import PurchaseOffer
from app.modules.offers.service import (
    activation_issue,
    check_activation,
    create_offers,
    delete_offer,
    eligible,
    get_offer,
    set_offer_status,
)
from app.modules.procurement.models import MoqCampaign, ProcurementBatch

router = APIRouter(tags=["offers"])


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid")


class OfferCreate(Input):
    variant_id: UUID
    purchase_type: str = Field(pattern="^(in_stock|preorder|moq)$")
    batch_id: UUID | None = None
    moq_campaign_id: UUID | None = None
    min_order_quantity: int = Field(default=1, gt=0)


class OfferPatch(Input):
    min_order_quantity: int | None = Field(default=None, gt=0)


class OfferStatus(Input):
    is_active: bool


def output(offer: PurchaseOffer, owner: bool = False):
    fields = (
        "id",
        "variant_id",
        "purchase_type",
        "batch_id",
        "moq_campaign_id",
        "selling_price",
        "shipping_fee",
        "min_order_quantity",
        "is_active",
    )
    data = {key: getattr(offer, key) for key in fields}
    if owner:
        data.update(
            {
                key: getattr(offer, key)
                for key in (
                    "pricing_mode",
                    "supplier_price",
                    "supplier_currency",
                    "estimated_expenses",
                    "markup_percentage",
                    "exchange_rate_id",
                    "pending_price",
                    "pending_exchange_rate_id",
                    "pending_pricing_snapshot",
                )
            }
        )
    return {
        key: str(value) if isinstance(value, Decimal) else value
        for key, value in data.items()
    }


@router.get("/variants/{identifier}/offers")
async def public_offers(identifier: UUID, session: AsyncSession = Depends(get_db)):
    variant = await session.get(ProductVariant, identifier)
    if variant is None or not variant.is_active:
        return []
    product = await session.get(
        __import__("app.modules.catalogue.models", fromlist=["Product"]).Product,
        variant.product_id,
    )
    if not product.is_active:
        return []
    offers = (
        await session.scalars(
            select(PurchaseOffer).where(
                PurchaseOffer.variant_id == identifier,
                PurchaseOffer.is_active.is_(True),
            )
        )
    ).all()
    return [output(offer) for offer in offers if await eligible(session, offer)]


@router.get("/admin/offers")
async def offers(
    variant_id: UUID | None = None,
    product_id: UUID | None = None,
    purchase_type: str | None = None,
    is_active: bool | None = None,
    limit: int = 20,
    offset: int = 0,
    session: AsyncSession = Depends(get_db),
    user: User = Depends(staff_permission("offers.read")),
):
    if limit < 1 or limit > 100 or offset < 0:
        raise HTTPException(422)
    query = select(PurchaseOffer).where(PurchaseOffer.deleted_at.is_(None))
    query = query.join(ProductVariant, ProductVariant.id == PurchaseOffer.variant_id)
    if product_id:
        query = query.where(ProductVariant.product_id == product_id)
    if variant_id:
        query = query.where(PurchaseOffer.variant_id == variant_id)
    if purchase_type:
        query = query.where(PurchaseOffer.purchase_type == purchase_type)
    if is_active is not None:
        query = query.where(PurchaseOffer.is_active == is_active)
    total = await session.scalar(select(func.count()).select_from(query.subquery()))
    entries = (
        await session.execute(
            query.add_columns(ProductVariant, ProcurementBatch, MoqCampaign)
            .outerjoin(ProcurementBatch, ProcurementBatch.id == PurchaseOffer.batch_id)
            .outerjoin(MoqCampaign, MoqCampaign.id == PurchaseOffer.moq_campaign_id)
            .order_by(PurchaseOffer.created_at, PurchaseOffer.id)
            .limit(limit)
            .offset(offset)
        )
    ).all()
    items = [
        {
            **output(row, user.role.name == "owner"),
            "activation_issue": activation_issue(row, variant, batch, campaign),
        }
        for row, variant, batch, campaign in entries
    ]
    if items and user.role.name == "owner":
        revisions = await session.execute(
            select(AuditLog.entity_id, AuditLog.action)
            .where(
                AuditLog.entity_type == "purchase_offers",
                AuditLog.entity_id.in_([str(item["id"]) for item in items]),
                AuditLog.action.in_(
                    (
                        "pricing.reject",
                        "pricing.approve",
                        "pricing.publish",
                        "pricing.propose",
                    )
                ),
            )
            .order_by(AuditLog.created_at.desc(), AuditLog.id.desc())
        )
        latest = {}
        for identifier, action in revisions:
            latest.setdefault(identifier, action)
        for item in items:
            item["last_proposal_rejected"] = (
                latest.get(str(item["id"])) == "pricing.reject"
            )
    return {
        "items": items,
        "total": total,
        "limit": limit,
        "offset": offset,
    }


@router.get("/admin/offers/{identifier}")
async def offer(
    identifier: UUID,
    session: AsyncSession = Depends(get_db),
    user: User = Depends(staff_permission("offers.read")),
):
    row = await get_offer(session, identifier)
    return {
        **output(row, user.role.name == "owner"),
        "activation_issue": await check_activation(session, row),
    }


@router.delete("/admin/offers/{identifier}")
async def remove_offer(
    identifier: UUID,
    request: Request,
    session: AsyncSession = Depends(get_db),
    user: User = Depends(require_permission("offers.deactivate")),
):
    await delete_offer(session, identifier, user.id, request.state.request_id)
    return {"id": identifier, "deleted": True}


@router.post("/admin/offers", status_code=201)
async def add_offer(
    payload: OfferCreate | list[OfferCreate],
    request: Request,
    session: AsyncSession = Depends(get_db),
    user: User = Depends(staff_permission("offers.create")),
):
    bulk = isinstance(payload, list)
    rows = payload if bulk else [payload]
    if not rows:
        raise HTTPException(422)
    for row in rows:
        if (row.purchase_type == "in_stock") != (row.batch_id is None):
            raise HTTPException(422, "Select an eligible procurement batch.")
        if (row.purchase_type == "moq") != (row.moq_campaign_id is not None):
            raise HTTPException(422, "Select an eligible campaign for this batch.")
    created = await create_offers(
        session, [row.model_dump() for row in rows], user.id, request.state.request_id
    )
    result = [output(offer, user.role.name == "owner") for offer in created]
    return result if bulk else result[0]


@router.patch("/admin/offers/{identifier}")
async def edit_offer(
    identifier: UUID,
    payload: OfferPatch,
    request: Request,
    session: AsyncSession = Depends(get_db),
    user: User = Depends(staff_permission("offers.update")),
):
    offer = await get_offer(session, identifier, lock=True)
    if offer.is_active:
        raise HTTPException(409)
    return output(
        await mutate(
            session,
            PurchaseOffer,
            payload.model_dump(exclude_unset=True),
            user_id=user.id,
            action="offers.update",
            identifier=identifier,
            request_id=request.state.request_id,
        ),
        user.role.name == "owner",
    )


@router.patch("/admin/offers/{identifier}/status")
async def change_offer_status(
    identifier: UUID,
    payload: OfferStatus,
    session: AsyncSession = Depends(get_db),
    user: User = Depends(current_user),
):
    required = "offers.activate" if payload.is_active else "offers.deactivate"
    if not any(permission.code == required for permission in user.role.permissions):
        raise HTTPException(403)
    return output(
        await set_offer_status(session, identifier, payload.is_active, user.id),
        user.role.name == "owner",
    )
