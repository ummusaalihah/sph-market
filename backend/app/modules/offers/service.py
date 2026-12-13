from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.audit.service import record_audit
from app.modules.catalogue.models import ProductVariant
from app.modules.offers.models import PurchaseOffer
from app.modules.procurement.models import MoqCampaign, ProcurementBatch


async def eligible(session: AsyncSession, offer: PurchaseOffer) -> bool:
    variant = await session.get(ProductVariant, offer.variant_id)
    if variant is None or not variant.is_active or offer.selling_price <= 0:
        return False
    if offer.purchase_type == "in_stock":
        return variant.stock_quantity > 0
    batch = await session.get(ProcurementBatch, offer.batch_id)
    if batch is None or batch.status != "open" or batch.closes_at <= datetime.now(UTC):
        return False
    if offer.purchase_type == "moq":
        campaign = await session.get(MoqCampaign, offer.moq_campaign_id)
        return (
            campaign is not None
            and campaign.batch_id == batch.id
            and campaign.status == "open"
        )
    return True


async def set_offer_status(
    session: AsyncSession, identifier: UUID, active: bool, actor_id: UUID
) -> PurchaseOffer:
    offer = await session.scalar(
        select(PurchaseOffer).where(PurchaseOffer.id == identifier).with_for_update()
    )
    if offer is None:
        raise ValueError("Offer not found")
    if active and not await eligible(session, offer):
        raise ValueError("Offer is not eligible for activation")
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
