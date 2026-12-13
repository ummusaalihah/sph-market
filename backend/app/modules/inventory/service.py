from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.audit.models import AuditLog
from app.modules.audit.service import record_audit
from app.modules.catalogue.models import ProductVariant
from app.modules.inventory.models import IncomingStock
from app.modules.procurement.models import ProcurementBatch


async def adjust_stock(
    session: AsyncSession,
    variant_id: UUID,
    quantity_change: int,
    reason: str,
    idempotency_key: str,
    actor_id: UUID,
) -> int:
    if not reason.strip() or not idempotency_key.strip() or quantity_change == 0:
        raise ValueError(
            "A nonzero adjustment, reason and idempotency key are required"
        )
    await session.execute(
        text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"),
        {"key": f"stock:{variant_id}:{idempotency_key}"},
    )
    previous = await session.scalar(
        select(AuditLog).where(
            AuditLog.action == "inventory.adjust",
            AuditLog.entity_id == str(variant_id),
            AuditLog.description == idempotency_key,
        )
    )
    if previous:
        if (
            previous.new_values.get("difference") != quantity_change
            or previous.new_values.get("reason") != reason
        ):
            raise ValueError("Idempotency key reused with different adjustment")
        return previous.new_values["after"]
    variant = await session.scalar(
        select(ProductVariant)
        .where(ProductVariant.id == variant_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if variant is None:
        raise ValueError("Variant does not exist")
    before = variant.stock_quantity
    after = before + quantity_change
    if after < 0:
        raise ValueError("Stock cannot be negative")
    variant.stock_quantity = after
    await record_audit(
        session,
        actor_type="user",
        actor_id=actor_id,
        action="inventory.adjust",
        entity_type="product_variants",
        entity_id=str(variant_id),
        description=idempotency_key,
        old_values={"before": before},
        new_values={"after": after, "difference": quantity_change, "reason": reason},
    )
    await session.commit()
    return after


async def create_incoming(
    session: AsyncSession,
    variant_id: UUID,
    batch_id: UUID,
    expected_quantity: int,
    actor_id: UUID,
) -> IncomingStock:
    if (
        expected_quantity <= 0
        or await session.get(ProductVariant, variant_id) is None
        or await session.get(ProcurementBatch, batch_id) is None
    ):
        raise ValueError("Invalid incoming stock")
    item = IncomingStock(
        variant_id=variant_id,
        batch_id=batch_id,
        expected_quantity=expected_quantity,
        created_by=actor_id,
    )
    session.add(item)
    try:
        await session.flush()
    except IntegrityError as exc:
        await session.rollback()
        raise ValueError(
            "Incoming stock already exists for this variant and batch"
        ) from exc
    await record_audit(
        session,
        actor_type="user",
        actor_id=actor_id,
        action="incoming.create",
        entity_type="incoming_stock",
        entity_id=str(item.id),
        new_values={
            "expected_quantity": expected_quantity,
            "variant_id": str(variant_id),
            "batch_id": str(batch_id),
        },
    )
    await session.commit()
    await session.refresh(item)
    return item


async def receive_incoming(
    session: AsyncSession,
    identifier: UUID,
    cumulative_quantity: int,
    finalize: bool,
    actor_id: UUID,
) -> IncomingStock:
    item = await session.scalar(
        select(IncomingStock)
        .where(IncomingStock.id == identifier)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if item is None or item.status == "cancelled":
        raise ValueError("Incoming stock is unavailable")
    if item.status == "received":
        if cumulative_quantity != item.received_quantity:
            raise ValueError("Final receipt cannot be changed")
        return item
    if (
        cumulative_quantity < item.received_quantity
        or cumulative_quantity > item.expected_quantity
        or cumulative_quantity < 0
    ):
        raise ValueError("Invalid cumulative receipt")
    variant = await session.scalar(
        select(ProductVariant)
        .where(ProductVariant.id == item.variant_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    difference = cumulative_quantity - item.received_quantity
    before = variant.stock_quantity
    variant.stock_quantity += difference
    old_received = item.received_quantity
    item.received_quantity = cumulative_quantity
    if finalize or cumulative_quantity == item.expected_quantity:
        item.status = "received"
        item.received_at = datetime.now(UTC)
    elif cumulative_quantity:
        item.status = "partially_received"
    if difference or finalize:
        await record_audit(
            session,
            actor_type="user",
            actor_id=actor_id,
            action="incoming.receive",
            entity_type="incoming_stock",
            entity_id=str(identifier),
            old_values={"received": old_received, "stock": before},
            new_values={
                "received": cumulative_quantity,
                "stock": variant.stock_quantity,
                "difference": difference,
                "finalize": finalize,
                "reason": "confirmed receipt",
            },
        )
    await session.commit()
    await session.refresh(item)
    return item


async def cancel_incoming(
    session: AsyncSession, identifier: UUID, reason: str, actor_id: UUID
) -> IncomingStock:
    item = await session.scalar(
        select(IncomingStock).where(IncomingStock.id == identifier).with_for_update()
    )
    if item is None or item.status in ("received", "cancelled") or not reason.strip():
        raise ValueError("Incoming stock cannot be cancelled")
    item.status = "cancelled"
    await record_audit(
        session,
        actor_type="user",
        actor_id=actor_id,
        action="incoming.cancel",
        entity_type="incoming_stock",
        entity_id=str(identifier),
        new_values={
            "received": item.received_quantity,
            "unreceived": item.expected_quantity - item.received_quantity,
            "reason": reason,
        },
    )
    await session.commit()
    return item


async def update_incoming(
    session: AsyncSession, identifier: UUID, expected_quantity: int, actor_id: UUID
) -> IncomingStock:
    item = await session.scalar(
        select(IncomingStock).where(IncomingStock.id == identifier).with_for_update()
    )
    if (
        item is None
        or item.status in ("received", "cancelled")
        or expected_quantity < item.received_quantity
        or expected_quantity <= 0
    ):
        raise ValueError("Incoming quantity cannot be changed")
    old = item.expected_quantity
    item.expected_quantity = expected_quantity
    await record_audit(
        session,
        actor_type="user",
        actor_id=actor_id,
        action="incoming.update",
        entity_type="incoming_stock",
        entity_id=str(identifier),
        old_values={"expected_quantity": old},
        new_values={"expected_quantity": expected_quantity},
    )
    await session.commit()
    return item
