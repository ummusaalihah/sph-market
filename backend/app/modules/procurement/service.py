from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.audit.service import record_audit
from app.modules.procurement.models import MoqCampaign, ProcurementBatch


async def open_batch(
    session: AsyncSession, identifier: UUID, actor_id: UUID
) -> ProcurementBatch:
    batch = await session.scalar(
        select(ProcurementBatch)
        .where(ProcurementBatch.id == identifier)
        .with_for_update()
    )
    now = datetime.now(UTC)
    if batch is None or batch.status != "draft" or batch.closes_at <= now:
        raise ValueError("Batch cannot be opened")
    batch.status = "open"
    batch.opens_at = now
    batch.version += 1
    await record_audit(
        session,
        actor_type="user",
        actor_id=actor_id,
        action="batches.open",
        entity_type="procurement_batches",
        entity_id=str(identifier),
        old_values={"status": "draft"},
        new_values={"status": "open"},
    )
    await session.commit()
    return batch


async def close_batch(
    session: AsyncSession, identifier: UUID, actor_id: UUID
) -> ProcurementBatch:
    batch = await session.scalar(
        select(ProcurementBatch)
        .where(ProcurementBatch.id == identifier)
        .with_for_update()
    )
    now = datetime.now(UTC)
    if batch is None or batch.status != "open" or batch.closes_at > now:
        raise ValueError("Batch is not expired and open")
    campaigns = (
        await session.scalars(
            select(MoqCampaign)
            .where(MoqCampaign.batch_id == identifier)
            .with_for_update()
        )
    ).all()
    if any(campaign.status == "open" for campaign in campaigns):
        raise ValueError("Open MOQ campaigns require payment-based qualification (M5)")
    for campaign in campaigns:
        if campaign.status == "draft":
            campaign.status = "cancelled"
            campaign.closed_at = now
            campaign.version += 1
            await record_audit(
                session,
                actor_type="user",
                actor_id=actor_id,
                action="moq_campaigns.close",
                entity_type="moq_campaigns",
                entity_id=str(campaign.id),
                new_values={"status": campaign.status},
            )
    batch.status = "closed"
    batch.closed_at = now
    batch.version += 1
    await record_audit(
        session,
        actor_type="user",
        actor_id=actor_id,
        action="batches.close",
        entity_type="procurement_batches",
        entity_id=str(identifier),
        old_values={"status": "open"},
        new_values={"status": "closed"},
    )
    await session.commit()
    return batch


async def cancel_batch(
    session: AsyncSession, identifier: UUID, reason: str, actor_id: UUID
) -> ProcurementBatch:
    batch = await session.scalar(
        select(ProcurementBatch)
        .where(ProcurementBatch.id == identifier)
        .with_for_update()
    )
    if batch is None or batch.status not in ("draft", "open") or not reason.strip():
        raise ValueError("Batch cannot be cancelled")
    campaigns = (
        await session.scalars(
            select(MoqCampaign)
            .where(MoqCampaign.batch_id == identifier)
            .with_for_update()
        )
    ).all()
    for campaign in campaigns:
        if campaign.status in ("draft", "open"):
            campaign.status = "cancelled"
            campaign.version += 1
            await record_audit(
                session,
                actor_type="user",
                actor_id=actor_id,
                action="moq_campaigns.cancel",
                entity_type="moq_campaigns",
                entity_id=str(campaign.id),
                new_values={"reason": reason},
            )
    batch.status = "cancelled"
    batch.cancelled_at = datetime.now(UTC)
    batch.cancellation_reason = reason
    batch.version += 1
    await record_audit(
        session,
        actor_type="user",
        actor_id=actor_id,
        action="batches.cancel",
        entity_type="procurement_batches",
        entity_id=str(identifier),
        new_values={"reason": reason},
    )
    await session.commit()
    return batch


async def cancel_campaign(
    session: AsyncSession, identifier: UUID, reason: str, actor_id: UUID
) -> MoqCampaign:
    campaign = await session.scalar(
        select(MoqCampaign).where(MoqCampaign.id == identifier).with_for_update()
    )
    if (
        campaign is None
        or campaign.status not in ("draft", "open")
        or not reason.strip()
    ):
        raise ValueError("Campaign cannot be cancelled")
    campaign.status = "cancelled"
    campaign.version += 1
    await record_audit(
        session,
        actor_type="user",
        actor_id=actor_id,
        action="moq_campaigns.cancel",
        entity_type="moq_campaigns",
        entity_id=str(identifier),
        new_values={"reason": reason},
    )
    await session.commit()
    return campaign
