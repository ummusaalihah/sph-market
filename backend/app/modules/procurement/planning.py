"""Transactional planning operations. Commercial changes use the normal pricing workflow."""

from collections import defaultdict
from datetime import UTC, datetime
from decimal import Decimal
from uuid import uuid5
from zoneinfo import ZoneInfo

from fastapi.encoders import jsonable_encoder
from sqlalchemy import func, or_, select, text

from app.core.exceptions import (
    ConflictError,
    PermissionDeniedError,
    ResourceNotFoundError,
)
from app.modules.audit.models import AuditLog
from app.modules.audit.service import record_audit
from app.modules.catalogue.models import Product, ProductVariant
from app.modules.identity.models import User
from app.modules.notifications.service import queue_event
from app.modules.offers.models import PurchaseOffer
from app.modules.orders.models import Order
from app.modules.orders.service import fingerprint
from app.modules.pricing.service import price_snapshot, stage_price
from app.modules.procurement.models import MoqCampaign, ProcurementBatch


def require(user, *codes):
    if not set(codes).issubset({p.code for p in user.role.permissions}):
        raise PermissionDeniedError()


async def audit(s, user, row, action, old=None, new=None):
    await record_audit(
        s,
        actor_type="user",
        actor_id=user.id,
        action=action,
        entity_type=row.__tablename__,
        entity_id=str(row.id),
        old_values=jsonable_encoder(old),
        new_values=jsonable_encoder(new),
    )


async def locked(s, model, identifier):
    result = await s.get(
        model, identifier, with_for_update=True, populate_existing=True
    )
    if result is None:
        raise ResourceNotFoundError()
    return result


def check_dates(close, arrival):
    if not close or (arrival and arrival <= close):
        raise ConflictError("Estimated arrival must follow closing.")


async def schedule_notifications(s, batch):
    orders = await s.scalars(
        select(Order)
        .where(
            Order.batch_id == batch.id,
            Order.status.in_(("pending", "confirmed", "procured", "in_transit")),
        )
        .order_by(Order.id)
    )

    def local(value):
        return (
            value.astimezone(ZoneInfo("Africa/Lagos")).strftime("%d %b %Y, %H:%M WAT")
            if value
            else "To be confirmed"
        )

    for order in orders:
        await queue_event(
            s,
            order,
            "batch_schedule_changed",
            f"{order.id}:{batch.version}",
            parameters=[
                order.reference,
                local(batch.closes_at),
                local(batch.estimated_arrival_at),
            ],
        )


async def change_batch(s, user, identifier, changes):
    batch = await locked(s, ProcurementBatch, identifier)
    if changes.pop("version", batch.version) != batch.version:
        raise ConflictError("Batch changed. Refresh before editing.")
    changes = {k: v for k, v in changes.items() if getattr(batch, k) != v}
    now = datetime.now(UTC)
    if (
        batch.status not in {"draft", "open", "closed", "procured", "in_transit"}
        or any(k != "estimated_arrival_at" for k in changes)
        and batch.status not in {"draft", "open"}
    ):
        raise ConflictError("Only the expected arrival can change after closing.")
    if not changes.get("name", batch.name) or not changes.get(
        "shipping_method", batch.shipping_method
    ):
        raise ConflictError("Enter a batch name and shipping method.")
    close = changes.get("closes_at", batch.closes_at)
    arrival = changes.get("estimated_arrival_at", batch.estimated_arrival_at)
    check_dates(close, arrival)
    if "closes_at" in changes and (
        close <= now
        or (
            batch.status == "open"
            and (batch.closes_at <= now or close < batch.closes_at)
        )
    ):
        raise ConflictError(
            "Only a future extension before the current deadline is allowed."
        )
    if "shipping_method" in changes:
        if batch.status != "draft":
            raise ConflictError("Shipping can only change on a draft.")
        rows = list(
            await s.scalars(
                select(PurchaseOffer)
                .where(
                    PurchaseOffer.batch_id == identifier,
                    PurchaseOffer.deleted_at.is_(None),
                )
                .order_by(PurchaseOffer.id)
                .with_for_update()
            )
        )
        if rows:
            require(user, "pricing.update")
            if user.role.name != "owner":
                raise PermissionDeniedError()
        for offer in rows:
            old = {
                "price": offer.selling_price,
                "shipping": offer.shipping_fee,
                "active": offer.is_active,
                "pending": offer.pending_price,
            }
            offer.is_active = False
            offer.shipping_fee = offer.selling_price = Decimal(0)
            offer.pending_price = offer.pending_exchange_rate_id = (
                offer.pending_pricing_snapshot
            ) = None
            offer.exchange_rate_id = None
            await audit(
                s, user, offer, "offers.freight_reset", old, {"batch_id": identifier}
            )
        if arrival and arrival == batch.estimated_arrival_at:
            raise ConflictError(
                "Update or clear the arrival estimate for the new shipping method."
            )
    if changes:
        old = {k: getattr(batch, k) for k in changes}
        for k, v in changes.items():
            setattr(batch, k, v)
        batch.version += 1
        await audit(s, user, batch, "batches.update", old, changes)
        if (
            batch.status != "draft"
            and {"estimated_arrival_at", "closes_at"} & changes.keys()
        ):
            await schedule_notifications(s, batch)
    await s.commit()
    return batch


async def terms_locked(s, identifier):
    return bool(
        await s.scalar(
            select(Order.id).where(Order.moq_campaign_id == identifier).limit(1)
        )
        or await s.scalar(
            select(PurchaseOffer.id)
            .where(
                PurchaseOffer.moq_campaign_id == identifier,
                PurchaseOffer.is_active.is_(True),
            )
            .limit(1)
        )
    )


async def change_campaign(s, user, identifier, changes):
    parent = await s.scalar(
        select(MoqCampaign.batch_id).where(MoqCampaign.id == identifier)
    )
    if not parent:
        raise ResourceNotFoundError()
    batch = await locked(s, ProcurementBatch, parent)
    campaign = await locked(s, MoqCampaign, identifier)
    if (
        campaign.status not in ("draft", "open")
        or batch.status not in ("draft", "open")
        or batch.closes_at <= datetime.now(UTC)
    ):
        raise ConflictError("Campaign editing has closed.")
    if changes.pop("version", campaign.version) != campaign.version:
        raise ConflictError("Campaign changed. Refresh before editing.")
    if any(v is None for k, v in changes.items() if k not in ("description", "terms")):
        raise ConflictError("Enter a name, target and qualification mode.")
    if campaign.status == "open" and await terms_locked(s, identifier):
        raise ConflictError(
            "An active offer or order already uses these terms. Create another campaign."
        )
    old = {k: getattr(campaign, k) for k in changes}
    for k, v in changes.items():
        setattr(campaign, k, v)
    campaign.version += 1
    await audit(s, user, campaign, "moq_campaigns.update", old, changes)
    await s.commit()
    return campaign


async def offer_rows(s, identifier, lock=False):
    q = (
        select(PurchaseOffer, ProductVariant, Product)
        .join(ProductVariant, ProductVariant.id == PurchaseOffer.variant_id)
        .join(Product, Product.id == ProductVariant.product_id)
        .where(PurchaseOffer.batch_id == identifier, PurchaseOffer.deleted_at.is_(None))
        .order_by(PurchaseOffer.id)
    )
    if lock:
        q = q.with_for_update(of=PurchaseOffer).execution_options(
            populate_existing=True
        )
    return (await s.execute(q)).all()


async def campaigns(s, identifier, lock=False):
    q = (
        select(MoqCampaign)
        .where(MoqCampaign.batch_id == identifier)
        .order_by(MoqCampaign.id)
    )
    if lock:
        q = q.with_for_update().execution_options(populate_existing=True)
    return {c.id: c for c in await s.scalars(q)}


async def issue(s, o, v, p, c):
    if not v.is_active:
        return "Inactive variant"
    if o.moq_campaign_id and (not c or c.status not in ("draft", "open")):
        return "Campaign unavailable"
    if o.pending_price is not None:
        return "Awaiting approval"
    if o.selling_price <= 0:
        return "Missing price"
    if o.pricing_mode == "dynamic":
        try:
            current = (await price_snapshot(s, o, {}))["inputs"]
        except ValueError as exc:
            return str(exc)
        if (
            current["exchange_rate_id"]
            != (str(o.exchange_rate_id) if o.exchange_rate_id else None)
            or Decimal(current["selling_price"]) != o.selling_price
        ):
            return "Refresh pricing"
    return None if p.is_active else "Publish product after activation"


async def plan(s, identifier, *, approver=False):
    batch = await s.get(ProcurementBatch, identifier)
    if batch is None:
        raise ResourceNotFoundError()
    groups = await campaigns(s, identifier)
    rows = await offer_rows(s, identifier)
    overlaps = defaultdict(set)
    for vid, name in await s.execute(
        select(PurchaseOffer.variant_id, ProcurementBatch.name)
        .join(ProcurementBatch, PurchaseOffer.batch_id == ProcurementBatch.id)
        .where(
            PurchaseOffer.variant_id.in_([o.variant_id for o, _, _ in rows]),
            PurchaseOffer.is_active.is_(True),
            PurchaseOffer.deleted_at.is_(None),
            ProcurementBatch.id != identifier,
            ProcurementBatch.status == "open",
            ProcurementBatch.closes_at > datetime.now(UTC),
        )
    ):
        overlaps[vid].add(name)
    result = []
    for o, v, p in rows:
        c = groups.get(o.moq_campaign_id)
        problem = await issue(s, o, v, p, c)
        result.append(
            {
                "id": o.id,
                "variant_id": v.id,
                "product_id": p.id,
                "product": p.name,
                "variant": v.name,
                "sku": v.sku,
                "minimum": o.min_order_quantity,
                "active": o.is_active,
                "price": str(o.selling_price),
                "shipping": str(o.shipping_fee),
                "dynamic": o.pricing_mode == "dynamic",
                "campaign_id": o.moq_campaign_id,
                "campaign": c.name if c else None,
                "issue": problem,
                "overlap": sorted(overlaps[v.id]),
                "pending": str(o.pending_price)
                if o.pending_price is not None
                else None,
                "stamp": stamp(o),
                **(
                    {
                        "proposal_key": o.pending_pricing_snapshot.get("fingerprint"),
                        "proposed_shipping": o.pending_pricing_snapshot.get(
                            "inputs", {}
                        ).get("shipping_fee"),
                        "proposed_mode": o.pending_pricing_snapshot.get(
                            "inputs", {}
                        ).get("pricing_mode"),
                    }
                    if approver and o.pending_pricing_snapshot
                    else {}
                ),
            }
        )
    return {
        "offers": sorted(result, key=lambda x: (x["product"], x["variant"])),
        "version": batch.version,
        "campaigns": [
            {
                "id": c.id,
                "name": c.name,
                "version": c.version,
                "mode": c.qualification_mode,
                "minimum": c.min_quantity,
                "terms": c.terms,
                "status": c.status,
            }
            for c in groups.values()
        ],
    }


def stamp(o):
    return fingerprint(
        [
            str(o.id),
            o.updated_at.isoformat(),
            str(o.selling_price),
            str(o.shipping_fee),
            str(o.pending_price),
            o.is_active,
        ]
    )


async def duplicate(s, user, identifier, data):
    require(user, "offers.read", "offers.create", "batches.read")
    key = uuid5(user.id, "batch:" + str(data.key))
    signature = fingerprint([str(identifier), data.model_dump(mode="json")])
    await s.execute(
        text("SELECT pg_advisory_xact_lock(hashtextextended(:ref,0))"),
        {"ref": str(key)},
    )
    existing = await s.get(ProcurementBatch, key)
    if existing:
        log = await s.scalar(
            select(AuditLog).where(
                AuditLog.entity_id == str(key), AuditLog.action == "batches.duplicate"
            )
        )
        if not log or log.new_values["signature"] != signature:
            raise ConflictError("This copy was already saved. Refresh the batch list.")
        return existing
    rows = await offer_rows(s, identifier, True)
    source = await locked(s, ProcurementBatch, identifier)
    if source.version != data.version or data.closes_at <= datetime.now(UTC):
        raise ConflictError("Refresh the source and choose a future deadline.")
    check_dates(data.closes_at, data.estimated_arrival_at)
    if (
        source.shipping_method != data.shipping_method
        and data.estimated_arrival_at
        and data.estimated_arrival_at == source.estimated_arrival_at
    ):
        raise ConflictError("Review the new freight arrival date.")
    groups = await campaigns(s, identifier, True)
    chosen = {i.id: i for i in data.offers}
    edits = {i.id: i for i in data.campaigns}
    if (
        len(chosen) != len(data.offers)
        or len(edits) != len(data.campaigns)
        or not chosen.keys() <= {o.id for o, _, _ in rows}
    ):
        raise ConflictError("Refresh the source offers and remove duplicates.")
    used = {
        o.moq_campaign_id for o, _, _ in rows if o.id in chosen and o.moq_campaign_id
    }
    if edits.keys() != used:
        raise ConflictError("Review the included campaigns.")
    if used:
        require(user, "moq_campaigns.manage", "moq_campaigns.read")
    if data.pricing != "manual":
        require(user, "pricing.update")
        if user.role.name != "owner":
            raise PermissionDeniedError()
    for cid, edit in edits.items():
        old = groups.get(cid)
        if not old or old.version != edit.version:
            raise ConflictError("Campaign changed. Refresh before copying.")
        if (
            any(o.moq_campaign_id == cid and o.id not in chosen for o, _, _ in rows)
            and not edit.reviewed
        ):
            raise ConflictError("Review the target for partially copied campaigns.")
    batch = ProcurementBatch(
        id=key,
        reference="B-" + key.hex[:16].upper(),
        name=data.name,
        description=data.description,
        shipping_method=data.shipping_method,
        closes_at=data.closes_at,
        estimated_arrival_at=data.estimated_arrival_at,
        created_by=user.id,
        status="draft",
    )
    s.add(batch)
    await s.flush()
    mapped = {}
    for cid, edit in edits.items():
        old = groups[cid]
        c = MoqCampaign(
            batch_id=batch.id,
            name=edit.name,
            description=old.description,
            terms=edit.terms,
            qualification_mode=edit.mode,
            min_quantity=edit.minimum,
            status="draft",
            created_by=user.id,
        )
        s.add(c)
        await s.flush()
        mapped[cid] = c.id
        await audit(
            s,
            user,
            c,
            "moq_campaigns.create",
            new={
                "source": cid,
                "batch": batch.id,
                "minimum": edit.minimum,
                "mode": edit.mode,
            },
        )
    for old, _, _ in rows:
        item = chosen.get(old.id)
        if not item:
            continue
        if stamp(old) != item.stamp:
            raise ConflictError(
                "Source pricing or selection changed. Refresh before copying."
            )
        o = PurchaseOffer(
            batch_id=batch.id,
            variant_id=old.variant_id,
            purchase_type=old.purchase_type,
            moq_campaign_id=mapped.get(old.moq_campaign_id),
            min_order_quantity=old.min_order_quantity,
            created_by=user.id,
            selling_price=Decimal(0),
            is_active=False,
        )
        s.add(o)
        await s.flush()
        if data.pricing != "manual" and old.selling_price > 0:
            if (
                item.shipping is None
                and source.shipping_method != batch.shipping_method
            ):
                raise ConflictError("Enter shipping for the new freight method.")
            proposed = {
                "pricing_mode": "fixed",
                "selling_price": old.selling_price,
                "shipping_fee": old.shipping_fee
                if item.shipping is None
                else item.shipping,
            }
            if data.pricing == "fx" and old.pricing_mode == "dynamic":
                proposed.update(
                    pricing_mode="dynamic",
                    supplier_price=old.supplier_price,
                    supplier_currency=old.supplier_currency,
                    estimated_expenses=old.estimated_expenses,
                )
                if old.markup_percentage is not None:
                    proposed["markup_percentage"] = old.markup_percentage
            elif item.price is not None:
                proposed["selling_price"] = item.price
            try:
                await stage_price(s, o, proposed, user.id, review=True)
            except ValueError as exc:
                raise ConflictError(str(exc)) from exc
        await audit(
            s, user, o, "offers.create", new={"batch": batch.id, "source": old.id}
        )
    await audit(
        s,
        user,
        batch,
        "batches.duplicate",
        new={
            "source": identifier,
            "signature": signature,
            "count": len(chosen),
            "pricing": data.pricing,
        },
    )
    await s.commit()
    return batch


async def apply_selection(s, user, identifier, data, *, pricing=False):
    if pricing:
        require(user, "pricing.update")
        if user.role.name != "owner":
            raise PermissionDeniedError()
    rows = await offer_rows(s, identifier, True)
    batch = await locked(s, ProcurementBatch, identifier)
    groups = await campaigns(s, identifier, True)
    if (
        batch.status not in ("draft", "open")
        or batch.closes_at <= datetime.now(UTC)
        or batch.version != data.version
    ):
        raise ConflictError("Check the batch deadline and refresh its details.")
    chosen = {i.id: i for i in data.offers}
    if len(chosen) != len(data.offers) or not chosen.keys() <= {
        o.id for o, _, _ in rows
    }:
        raise ConflictError("Selection changed. Review the offers again.")
    if not pricing:
        require(user, "offers.activate")
        if batch.status == "draft":
            require(user, "batches.open")
            batch.status = "open"
            batch.opens_at = datetime.now(UTC)
            await audit(
                s, user, batch, "batches.open", {"status": "draft"}, {"status": "open"}
            )
        vids = {o.variant_id for o, _, _ in rows if o.id in chosen}
        list(
            await s.scalars(
                select(ProductVariant)
                .where(ProductVariant.id.in_(vids))
                .order_by(ProductVariant.id)
                .with_for_update()
                .execution_options(populate_existing=True)
            )
        )
    opened = set()
    for o, v, p in rows:
        item = chosen.get(o.id)
        if not item:
            continue
        if stamp(o) != item.stamp:
            raise ConflictError("The offer changed. Review the current prices.")
        if pricing:
            if item.price is None or item.shipping is None:
                raise ConflictError(
                    "Enter a price and shipping fee for every selection."
                )
            try:
                await stage_price(
                    s,
                    o,
                    {
                        "pricing_mode": "fixed",
                        "selling_price": item.price,
                        "shipping_fee": item.shipping,
                    },
                    user.id,
                    review=True,
                )
            except ValueError as exc:
                raise ConflictError(str(exc)) from exc
            continue
        c = groups.get(o.moq_campaign_id)
        if c and data.campaign_versions.get(c.id) != c.version:
            raise ConflictError("Campaign terms changed. Review them before opening.")
        problem = await issue(s, o, v, p, c)
        if problem and problem != "Publish product after activation":
            raise ConflictError(f"{v.sku} — {problem}")
        if c and c.status == "draft":
            require(user, "moq_campaigns.manage")
            c.status = "open"
            opened.add(c.id)
            await audit(
                s,
                user,
                c,
                "moq_campaigns.open",
                {"status": "draft"},
                {"status": "open"},
            )
        if not o.is_active:
            o.is_active = True
            await audit(
                s, user, o, "offers.activate", {"is_active": False}, {"is_active": True}
            )
    if batch.closes_at <= datetime.now(UTC):
        raise ConflictError("The batch deadline has passed.")
    for c in groups.values():
        if c.id in opened:
            c.version += 1
    batch.version += 1
    await audit(
        s,
        user,
        batch,
        "batches.propose_prices" if pricing else "batches.activate_selection",
        new={"offers": list(chosen)},
    )
    await s.commit()
    return batch


async def search_variants(s, search, products, offset):
    q = (
        select(ProductVariant, Product.name)
        .join(Product, Product.id == ProductVariant.product_id)
        .where(ProductVariant.is_active.is_(True))
    )
    if search:
        q = q.where(
            or_(
                *(
                    col.icontains(search, autoescape=True)
                    for col in (Product.name, ProductVariant.sku, ProductVariant.name)
                )
            )
        )
    if products:
        q = q.where(Product.id.in_(products))
    rows = (
        await s.execute(
            q.order_by(Product.name, ProductVariant.name, ProductVariant.id)
            .offset(offset)
            .limit(31)
        )
    ).all()
    return {
        "more": len(rows) > 30,
        "variants": [
            {"id": v.id, "product": name, "name": v.name, "sku": v.sku}
            for v, name in rows[:30]
        ],
    }


async def activity(s, identifier):
    ids = [
        identifier,
        *list(
            await s.scalars(
                select(MoqCampaign.id).where(MoqCampaign.batch_id == identifier)
            )
        ),
        *list(
            await s.scalars(
                select(PurchaseOffer.id).where(PurchaseOffer.batch_id == identifier)
            )
        ),
    ]
    rows = await s.execute(
        select(
            AuditLog.action, AuditLog.created_at, User.full_name, AuditLog.entity_type
        )
        .outerjoin(User, User.id == AuditLog.actor_id)
        .where(
            AuditLog.entity_type.in_(
                ("procurement_batches", "moq_campaigns", "purchase_offers")
            ),
            AuditLog.entity_id.in_([str(i) for i in ids]),
        )
        .order_by(AuditLog.created_at.desc())
        .limit(100)
    )
    return [
        {"action": a, "time": t, "actor": name or "System", "entity": entity}
        for a, t, name, entity in rows
    ]


async def batch_metrics(s):
    orders = dict(
        (
            await s.execute(
                select(Order.batch_id, func.count())
                .where(Order.batch_id.is_not(None))
                .group_by(Order.batch_id)
            )
        ).all()
    )
    products = await s.execute(
        select(
            PurchaseOffer.batch_id,
            func.count(func.distinct(ProductVariant.product_id)),
            func.count(func.distinct(ProductVariant.product_id)).filter(
                or_(
                    PurchaseOffer.pending_price.is_not(None),
                    PurchaseOffer.selling_price <= 0,
                )
            ),
        )
        .join(ProductVariant, ProductVariant.id == PurchaseOffer.variant_id)
        .where(PurchaseOffer.deleted_at.is_(None), PurchaseOffer.batch_id.is_not(None))
        .group_by(PurchaseOffer.batch_id)
    )
    stats = {k: {"products": n, "pricing": pending} for k, n, pending in products}
    return {
        b.id: {
            "orders": orders.get(b.id, 0),
            **stats.get(b.id, {"products": 0, "pricing": 0}),
        }
        for b in await s.scalars(select(ProcurementBatch))
    }
