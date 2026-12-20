from datetime import UTC, datetime
from decimal import Decimal
from uuid import UUID

from fastapi.encoders import jsonable_encoder
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import ConflictError, ResourceNotFoundError
from app.modules.audit.service import record_audit
from app.modules.catalogue.models import ProductVariant
from app.modules.offers.models import PurchaseOffer
from app.modules.procurement.models import MoqCampaign, ProcurementBatch


async def get_offer(
    session: AsyncSession, identifier: UUID, *, lock: bool = False
) -> PurchaseOffer:
    query = select(PurchaseOffer).where(
        PurchaseOffer.id == identifier, PurchaseOffer.deleted_at.is_(None)
    )
    if lock:
        query = query.with_for_update().execution_options(populate_existing=True)
    offer = await session.scalar(query)
    if offer is None:
        raise ResourceNotFoundError("Offer not found. Refresh the offer list.")
    return offer


async def delete_offer(
    session: AsyncSession, identifier: UUID, actor_id: UUID, request_id: str
) -> None:
    offer = await get_offer(session, identifier, lock=True)
    before = {
        "is_active": offer.is_active,
        "pending_price": offer.pending_price,
        "pending_pricing_snapshot": offer.pending_pricing_snapshot,
        "pending_exchange_rate_id": offer.pending_exchange_rate_id,
    }
    offer.deleted_at = datetime.now(UTC)
    offer.is_active = False
    offer.pending_price = None
    offer.pending_exchange_rate_id = None
    offer.pending_pricing_snapshot = None
    await record_audit(
        session,
        actor_type="user",
        actor_id=actor_id,
        action="offers.delete",
        entity_type="purchase_offers",
        entity_id=str(identifier),
        old_values=jsonable_encoder(before),
        new_values={"deleted_at": offer.deleted_at.isoformat(), "is_active": False},
        request_id=request_id,
    )
    await session.commit()


def activation_issue(
    offer: PurchaseOffer,
    variant: ProductVariant | None,
    batch: ProcurementBatch | None,
    campaign: MoqCampaign | None,
) -> str | None:
    if offer.deleted_at is not None:
        return "This offer was deleted. Create a new purchase option."
    if variant is None or not variant.is_active:
        return "Activate the product variant first."
    if offer.selling_price <= 0:
        if offer.pending_price is not None:
            return "Approve the pending price in FX and pricing before activating this offer."
        return "Set and approve a selling price before activating this offer."
    if offer.purchase_type == "in_stock":
        if variant.stock_quantity == 0:
            return f"No stock available. Add stock to meet the minimum of {offer.min_order_quantity}."
        if variant.stock_quantity < offer.min_order_quantity:
            return f"Only {variant.stock_quantity} units available. Add stock or lower the minimum of {offer.min_order_quantity}."
        return None
    if (
        batch is None
        or batch.closes_at <= datetime.now(UTC)
        or batch.status not in ("draft", "open")
    ):
        return "This batch is unavailable or closed. Create an offer for an open batch."
    if batch.status != "open":
        return "Open the procurement batch before activating this offer."
    if offer.purchase_type == "moq":
        if campaign and campaign.batch_id == batch.id and campaign.status == "draft":
            return "Open the MOQ campaign before activating this offer."
        if not campaign or campaign.batch_id != batch.id or campaign.status != "open":
            return "Create an offer for an open MOQ campaign in this batch."
    return None


def terms_available(offer, variant, batch, campaign) -> bool:
    return activation_issue(offer, variant, batch, campaign) is None


async def check_activation(session: AsyncSession, offer: PurchaseOffer) -> str | None:
    variant = await session.get(ProductVariant, offer.variant_id)
    batch = (
        await session.get(ProcurementBatch, offer.batch_id) if offer.batch_id else None
    )
    campaign = (
        await session.get(MoqCampaign, offer.moq_campaign_id)
        if offer.moq_campaign_id
        else None
    )
    return activation_issue(offer, variant, batch, campaign)


async def eligible(session: AsyncSession, offer: PurchaseOffer) -> bool:
    return await check_activation(session, offer) is None


async def set_offer_status(
    session: AsyncSession, identifier: UUID, active: bool, actor_id: UUID
) -> PurchaseOffer:
    offer = await get_offer(session, identifier, lock=True)
    if active:
        issue = await check_activation(session, offer)
        if issue:
            raise ConflictError(issue)
    before = offer.is_active
    offer.is_active = active
    await record_audit(
        session,
        actor_type="user",
        actor_id=actor_id,
        action="offers.activate" if active else "offers.deactivate",
        entity_type="purchase_offers",
        entity_id=str(identifier),
        old_values={"is_active": before},
        new_values={"is_active": active},
    )
    await session.commit()
    return offer


async def create_offers(
    session: AsyncSession, rows: list[dict], actor_id: UUID, request_id: str
):
    """Serialize competing configurations per variant and commit the selection once."""
    batch_ids = {r["batch_id"] for r in rows if r["batch_id"]}
    campaign_ids = {r["moq_campaign_id"] for r in rows if r["moq_campaign_id"]}
    variant_ids = {r["variant_id"] for r in rows}

    async def locked(model, ids):
        if not ids:
            return {}
        statement = (
            select(model).where(model.id.in_(ids)).order_by(model.id).with_for_update()
        )
        return {row.id: row for row in (await session.scalars(statement)).all()}

    batches = await locked(ProcurementBatch, batch_ids)
    campaigns = await locked(MoqCampaign, campaign_ids)
    variants = await locked(ProductVariant, variant_ids)
    existing = set(
        (
            await session.execute(
                select(
                    PurchaseOffer.variant_id,
                    PurchaseOffer.purchase_type,
                    PurchaseOffer.batch_id,
                    PurchaseOffer.moq_campaign_id,
                ).where(
                    PurchaseOffer.variant_id.in_(variant_ids),
                    PurchaseOffer.deleted_at.is_(None),
                )
            )
        ).all()
    )
    created = []
    for row in rows:
        variant_id, kind, batch_id, campaign_id = (
            row["variant_id"],
            row["purchase_type"],
            row["batch_id"],
            row["moq_campaign_id"],
        )
        if variant_id not in variants:
            raise ResourceNotFoundError()
        if kind != "in_stock":
            batch = batches.get(batch_id)
            if not batch or batch.status not in ("open", "draft"):
                raise ConflictError("Select an eligible procurement batch.")
            if batch.closes_at <= datetime.now(UTC):
                raise ConflictError("This batch has already closed.")
        elif batch_id:
            raise ConflictError("In-stock offers cannot use a batch.")
        if kind == "moq":
            campaign = campaigns.get(campaign_id)
            if (
                not campaign
                or campaign.batch_id != batch_id
                or campaign.status not in ("open", "draft")
            ):
                raise ConflictError("Select an eligible campaign for this batch.")
        elif campaign_id:
            raise ConflictError("Only minimum quantity purchases use a campaign.")
        key = (variant_id, kind, batch_id, campaign_id)
        if key in existing:
            raise ConflictError(
                "This purchase option already exists. Edit the existing offer or change your selection."
            )
        existing.add(key)
        created.append(
            PurchaseOffer(
                **row,
                created_by=actor_id,
                selling_price=Decimal(0),
                pricing_mode="fixed",
                price_updated_at=datetime.now(UTC),
            )
        )
    session.add_all(created)
    await session.flush()
    for offer, row in zip(created, rows, strict=True):
        await record_audit(
            session,
            actor_type="user",
            actor_id=actor_id,
            action="offers.create",
            entity_type="purchase_offers",
            entity_id=str(offer.id),
            new_values=jsonable_encoder(row),
            request_id=request_id,
        )
    await session.commit()
    return created
