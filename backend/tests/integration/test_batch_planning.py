from datetime import UTC, datetime, timedelta
from decimal import Decimal
from uuid import uuid4

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import selectinload

from app.core.exceptions import ConflictError, PermissionDeniedError
from app.modules.catalogue.models import ProductVariant
from app.modules.identity.models import Permission, Role, User
from app.modules.notifications.models import Notification
from app.modules.offers.models import PurchaseOffer
from app.modules.orders.models import Order
from app.modules.pricing.service import approve_offer_price
from app.modules.procurement import planning
from app.modules.procurement.models import ProcurementBatch
from app.modules.procurement.router import CopyBatch, Selection
from tests.integration.test_combined_payments import basket

pytest_plugins = ("tests.integration.m2_fixtures",)
pytestmark = pytest.mark.asyncio


async def setup(s):
    orders, _, _ = await basket(s)
    owner = await s.scalar(
        select(User).options(selectinload(User.role).selectinload(Role.permissions))
    )
    owner.role.name = "owner"
    owner.role.permissions = [
        Permission(code=x)
        for x in (
            "batches.read",
            "batches.create",
            "offers.create",
            "offers.read",
            "offers.activate",
            "batches.open",
            "moq_campaigns.manage",
            "moq_campaigns.read",
            "pricing.update",
            "products.read",
            "audit_logs.read",
        )
    ]
    source = await s.get(ProcurementBatch, orders[1].batch_id)
    variant = await s.scalar(select(ProductVariant))
    second = ProductVariant(
        product_id=variant.product_id,
        sku="SECOND",
        name="Blue",
        attributes={"colour": "blue"},
        stock_quantity=0,
    )
    s.add(second)
    await s.flush()
    s.add(
        PurchaseOffer(
            variant_id=second.id,
            batch_id=source.id,
            moq_campaign_id=orders[-1].moq_campaign_id,
            purchase_type="moq",
            selling_price=Decimal(300),
            shipping_fee=Decimal(15),
            is_active=True,
            created_by=owner.id,
        )
    )
    await s.commit()
    data = await planning.plan(s, source.id)
    payload = CopyBatch(
        key=uuid4(),
        name="Next month",
        shipping_method="air",
        closes_at=datetime.now(UTC) + timedelta(days=10),
        version=data["version"],
        pricing="retain",
        offers=[{"id": o["id"], "stamp": o["stamp"]} for o in data["offers"]],
        campaigns=[
            {k: c[k] for k in ("id", "name", "mode", "version", "terms", "minimum")}
            for c in data["campaigns"]
        ],
    )
    return owner, source, payload


async def selection(s, b):
    data = await planning.plan(s, b.id)
    return Selection(
        version=data["version"],
        offers=[{"id": o["id"], "stamp": o["stamp"]} for o in data["offers"]],
        campaign_versions={c["id"]: c["version"] for c in data["campaigns"]},
    )


async def test_copy_once_approve_then_open_as_one_group(m2_session):
    s = m2_session
    owner, src, payload = await setup(s)
    target = await planning.duplicate(s, owner, src.id, payload)
    assert target.status == "draft" and target.reference != src.reference
    assert (await planning.duplicate(s, owner, src.id, payload)).id == target.id
    assert not await s.scalar(select(Order.id).where(Order.batch_id == target.id))
    rows = await planning.offer_rows(s, target.id)
    assert len(rows) == 3 and all(
        o.pending_price and not o.is_active and o.selling_price == 0 for o, _, _ in rows
    )
    groups = await planning.campaigns(s, target.id)
    assert len(groups) == 1 and payload.campaigns[0].id not in groups
    assert sum(o.moq_campaign_id in groups for o, _, _ in rows) == 2
    for offer, _, _ in rows:
        await approve_offer_price(
            s, offer.id, offer.pending_pricing_snapshot["fingerprint"], owner.id
        )
    data = await planning.plan(s, target.id)
    assert all(o["overlap"] and not o["issue"] for o in data["offers"])
    await planning.apply_selection(s, owner, target.id, await selection(s, target))
    assert target.status == "open" and all(c.status == "open" for c in groups.values())
    assert all(o.is_active for o, _, _ in rows)
    assert (await planning.batch_metrics(s))[target.id] == {
        "orders": 0,
        "products": 1,
        "pricing": 0,
    }
    assert len(await planning.activity(s, target.id)) >= 5


async def test_partial_copy_and_worker_boundaries(m2_session):
    s = m2_session
    owner, src, payload = await setup(s)
    group_offer = await s.scalar(
        select(PurchaseOffer.id)
        .where(PurchaseOffer.moq_campaign_id == payload.campaigns[0].id)
        .limit(1)
    )
    payload.offers = [o for o in payload.offers if o.id == group_offer]
    assert len(payload.campaigns) == 1
    with pytest.raises(ConflictError, match="partially"):
        await planning.duplicate(s, owner, src.id, payload)
    assert await s.scalar(select(func.count()).select_from(ProcurementBatch)) == 1
    payload.campaigns[0].reviewed = True
    owner.role.name = "worker"
    with pytest.raises(PermissionDeniedError):
        await planning.duplicate(s, owner, src.id, payload)
    payload.pricing = "manual"
    target = await planning.duplicate(s, owner, src.id, payload)
    offer = (await planning.offer_rows(s, target.id))[0][0]
    assert offer.pending_price is None and offer.selling_price == 0
    assert (await planning.search_variants(s, "second", [], 0))["variants"][0][
        "sku"
    ] == "SECOND"


async def test_deadlines_and_commitments(m2_session):
    s = m2_session
    owner, src, payload = await setup(s)
    with pytest.raises(ConflictError):
        await planning.change_batch(
            s, owner, src.id, {"closes_at": src.closes_at - timedelta(hours=1)}
        )
    with pytest.raises(ConflictError):
        await planning.change_campaign(
            s, owner, payload.campaigns[0].id, {"min_quantity": 42}
        )
    await planning.change_batch(
        s, owner, src.id, {"closes_at": src.closes_at + timedelta(days=1)}
    )
    assert (
        await s.scalar(
            select(func.count())
            .select_from(Notification)
            .where(Notification.event_type == "batch_schedule_changed")
        )
        == 2
    )
    target = await planning.duplicate(
        s, owner, src.id, payload.model_copy(update={"version": src.version})
    )
    await planning.change_batch(s, owner, target.id, {"shipping_method": "sea"})
    assert all(
        not o.pending_price and not o.selling_price
        for o, _, _ in await planning.offer_rows(s, target.id)
    )
    original = await planning.offer_rows(s, src.id)
    assert all(o.selling_price and o.is_active for o, _, _ in original)


async def test_preview_rejects_stale_version_and_blocks_partial_launch(m2_session):
    s = m2_session
    owner, src, payload = await setup(s)
    payload.pricing = "manual"
    b = await planning.duplicate(s, owner, src.id, payload)
    changes = await selection(s, b)
    for part in changes.offers:
        part.price = Decimal(500)
        part.shipping = Decimal(20)
    await planning.apply_selection(s, owner, b.id, changes, pricing=True)
    with pytest.raises(ConflictError):
        await planning.apply_selection(s, owner, b.id, changes)
    key = b.id
    with pytest.raises(ConflictError, match="Awaiting approval"):
        await planning.apply_selection(s, owner, b.id, await selection(s, b))
    await s.rollback()
    assert (await s.get(ProcurementBatch, key)).status == "draft"
    assert not any(o.is_active for o, _, _ in await planning.offer_rows(s, key))


async def test_planning_api_and_approval_visibility(m2_session):
    from httpx import ASGITransport, AsyncClient

    from app.core.config import Settings
    from app.db.session import get_db
    from app.main import create_app
    from app.modules.identity.dependencies import current_user

    s = m2_session
    user, source, data = await setup(s)
    user.role.permissions.append(Permission(code="pricing.approve"))
    await s.commit()
    app = create_app(Settings(_env_file=None, jwt_secret="k" * 40))

    async def db():
        yield s

    async def actor():
        return user

    app.dependency_overrides[get_db] = db
    app.dependency_overrides[current_user] = actor
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://testserver/api/v1/admin/"
    ) as client:
        assert (await client.get("batches")).json()[0]["orders"] == 2
        assert (
            len((await client.get("batch-variants?q=SECOND")).json()["variants"]) == 1
        )
        copy = await client.post(
            f"batches/{source.id}/duplicate", json=data.model_dump(mode="json")
        )
        assert copy.status_code == 201, copy.text
        path = "batches/" + copy.json()["id"] + "/plan"
        owner = (await client.get(path)).json()
        assert all(
            o["proposal_key"] and o["proposed_shipping"] for o in owner["offers"]
        )
        user.role.name = "worker"
        worker = (await client.get(path)).json()
        assert all(
            "proposal_key" not in o and "supplier_price" not in o
            for o in worker["offers"]
        )
        assert (
            await client.get("batches/" + copy.json()["id"] + "/activity")
        ).status_code == 403


@pytest.mark.parametrize("age", [1, 3])
async def test_copy_rechecks_automatic_rates_and_rolls_back_stale_fx(m2_session, age):
    from app.modules.pricing.models import CurrencySettings, ExchangeRate

    s = m2_session
    user, src, data = await setup(s)
    s.add(CurrencySettings(currency_code="USD", update_mode="automatic"))
    await s.flush()
    rate = ExchangeRate(
        base_currency="USD",
        rate=Decimal(1500),
        source_type="automatic",
        source="test",
        effective_at=datetime.now(UTC) - timedelta(hours=age),
    )
    s.add(rate)
    await s.flush()
    o = (await planning.offer_rows(s, src.id))[0][0]
    o.pricing_mode = "dynamic"
    o.supplier_currency = "USD"
    o.supplier_price = Decimal(2)
    o.exchange_rate_id = rate.id
    await s.commit()
    data.pricing = "fx"
    data.offers = (await selection(s, src)).offers
    if age > 2:
        with pytest.raises(ConflictError, match="stale"):
            await planning.duplicate(s, user, src.id, data)
        await s.rollback()
        assert await s.scalar(select(func.count()).select_from(ProcurementBatch)) == 1
    else:
        copy = await planning.duplicate(s, user, src.id, data)
        match = next(
            row
            for row, _, _ in await planning.offer_rows(s, copy.id)
            if row.pending_exchange_rate_id == rate.id
        )
        assert (
            match.pending_price == 3000
            and match.selling_price == 0
            and not match.is_active
        )
