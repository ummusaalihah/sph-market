import asyncio
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select
from sqlalchemy.orm import selectinload

from app.core.config import Settings
from app.db.session import get_db
from app.main import create_app
from app.modules.catalogue.models import Product, ProductVariant
from app.modules.identity.dependencies import current_user
from app.modules.identity.models import Permission, Role, User
from app.modules.inventory.models import IncomingStock
from app.modules.inventory.service import adjust_stock, receive_incoming
from app.modules.offers.models import PurchaseOffer
from app.modules.pricing.models import CurrencySettings, ExchangeRate
from app.modules.pricing.service import (
    approve_offer_price,
    calculate_dynamic_price,
    set_currency_mode,
    set_manual_rate,
    update_offer_price,
)
from app.modules.procurement.models import MoqCampaign, ProcurementBatch
from app.modules.procurement.permissions import provision_m3_permissions
from app.modules.procurement.service import close_batch, open_batch

pytest_plugins = ("tests.integration.m2_fixtures",)


@pytest.mark.asyncio
async def test_adjustment_never_makes_stock_negative(m2_session):
    session = m2_session
    role = Role(name="m3-worker")
    user = User(
        full_name="Worker",
        username="m3-worker",
        email="m3-worker@example.test",
        password_hash="unused",
        role=role,
        password_changed_at=datetime.now(UTC),
    )
    session.add(user)
    await session.flush()
    product = Product(name="Lamp", slug="lamp", created_by=user.id)
    variant = ProductVariant(product=product, sku="LAMP", name="Default", attributes={})
    session.add_all([product, variant])
    await session.flush()
    assert await adjust_stock(session, variant.id, 5, "count", "m3-1", user.id) == 5
    with pytest.raises(ValueError):
        await adjust_stock(session, variant.id, -6, "count", "m3-2", user.id)
    assert await adjust_stock(session, variant.id, 5, "count", "m3-1", user.id) == 5
    assert (await session.get(ProductVariant, variant.id)).stock_quantity == 5


@pytest.mark.asyncio
async def test_manual_fx_override_preserves_history(m2_session):
    session = m2_session
    role = Role(name="m3-owner")
    user = User(
        full_name="Owner",
        username="m3-owner",
        email="m3-owner@example.test",
        password_hash="unused",
        role=role,
        password_changed_at=datetime.now(UTC),
    )
    session.add(user)
    await session.flush()
    first = await set_manual_rate(
        session, "USD", Decimal("1500.00000000"), "desk", user.id
    )
    second = await set_manual_rate(
        session, "USD", Decimal("1520.00000000"), "desk", user.id
    )
    assert first.id != second.id
    assert (await session.get(CurrencySettings, "USD")).update_mode == "manual"
    rates = (
        await session.scalars(
            select(ExchangeRate).where(ExchangeRate.base_currency == "USD")
        )
    ).all()
    assert len(rates) == 2
    assert sum(rate.is_active for rate in rates) == 1
    with pytest.raises(ValueError, match="Fresh validated automatic rate"):
        await set_currency_mode(session, "USD", "automatic", user.id)
    assert (await session.get(CurrencySettings, "USD")).update_mode == "manual"


def test_dynamic_price_rounds_in_ngn_minor_units():
    assert calculate_dynamic_price(
        Decimal(10), Decimal(1500), Decimal(2), Decimal(100), Decimal(10)
    ) == Decimal("16940.00")


@pytest.mark.asyncio
async def test_batch_cannot_open_after_deadline(m2_session):
    session = m2_session
    role = Role(name="batch-worker")
    user = User(
        full_name="Worker",
        username="batch-worker",
        email="batch-worker@example.test",
        password_hash="unused",
        role=role,
        password_changed_at=datetime.now(UTC),
    )
    session.add(user)
    await session.flush()
    batch = ProcurementBatch(
        reference="B-1",
        name="Batch",
        shipping_method="sea",
        closes_at=datetime.now(UTC) - timedelta(minutes=1),
        created_by=user.id,
    )
    session.add(batch)
    await session.flush()
    with pytest.raises(ValueError):
        await open_batch(session, batch.id, user.id)
    assert batch.status == "draft"


@pytest.mark.asyncio
async def test_offer_price_approval_and_publication(m2_session):
    session = m2_session
    role = Role(
        name="owner",
        permissions=[
            Permission(code=code)
            for code in (
                "offers.create",
                "offers.activate",
                "products.publish",
                "pricing.update",
                "pricing.approve",
            )
        ],
    )
    user = User(
        full_name="Owner",
        username="offer-owner",
        email="offer-owner@example.test",
        password_hash="unused",
        role=role,
        password_changed_at=datetime.now(UTC),
    )
    session.add(user)
    await session.flush()
    product = Product(name="Clock", slug="clock", created_by=user.id)
    variant = ProductVariant(
        product=product, sku="CLOCK", name="Default", attributes={}, stock_quantity=3
    )
    session.add_all([product, variant])
    await session.flush()
    app = create_app(Settings(database_url="", test_database_url="", _env_file=None))

    async def db_override():
        yield session

    async def user_override():
        return user

    app.dependency_overrides[get_db] = db_override
    app.dependency_overrides[current_user] = user_override
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://testserver"
    ) as client:
        created = await client.post(
            "/api/v1/admin/offers",
            json={"variant_id": str(variant.id), "purchase_type": "in_stock"},
        )
        assert created.status_code == 201, created.text
        offer_id = created.json()["id"]
        proposed = await client.patch(
            f"/api/v1/admin/offers/{offer_id}/pricing",
            json={"pricing_mode": "fixed", "selling_price": "1000.00"},
        )
        assert proposed.status_code == 200, proposed.text
        assert proposed.json()["selling_price"] == "0.00"
        fingerprint = proposed.json()["pending_pricing_snapshot"]["fingerprint"]
        approved = await client.post(
            f"/api/v1/admin/offers/{offer_id}/pricing/approve",
            json={"expected_fingerprint": fingerprint},
        )
        assert approved.status_code == 200, approved.text
        assert approved.json()["selling_price"] == "1000.00"
        assert (
            await client.patch(
                f"/api/v1/admin/offers/{offer_id}/status", json={"is_active": True}
            )
        ).status_code == 200
        assert (
            await client.patch(
                f"/api/v1/admin/products/{product.id}/status", json={"is_active": True}
            )
        ).status_code == 200
        listing = await client.get("/api/v1/products?search=Clock")
        assert listing.json()["total"] == 1
        assert len((await client.get("/api/v1/products/clock")).json()["offers"]) == 1
        assert (
            len((await client.get(f"/api/v1/variants/{variant.id}/offers")).json()) == 1
        )
        user.role = Role(name="worker", permissions=[])
        assert (
            await client.patch(
                f"/api/v1/admin/offers/{offer_id}/pricing",
                json={"pricing_mode": "fixed", "selling_price": "1200.00"},
            )
        ).status_code == 403


@pytest.mark.asyncio
async def test_cumulative_receipt_does_not_double_stock(m2_session):
    session = m2_session
    role = Role(name="receipt-worker")
    user = User(
        full_name="Worker",
        username="receipt-worker",
        email="receipt-worker@example.test",
        password_hash="unused",
        role=role,
        password_changed_at=datetime.now(UTC),
    )
    session.add(user)
    await session.flush()
    product = Product(name="Chair", slug="chair", created_by=user.id)
    variant = ProductVariant(
        product=product, sku="CHAIR", name="Default", attributes={}
    )
    batch = ProcurementBatch(
        reference="RECEIPT",
        name="Batch",
        shipping_method="sea",
        closes_at=datetime.now(UTC) + timedelta(days=1),
        created_by=user.id,
    )
    item = IncomingStock(
        variant_id=variant.id,
        batch_id=batch.id,
        expected_quantity=5,
        created_by=user.id,
    )
    session.add_all([product, variant, batch])
    await session.flush()
    item.variant_id, item.batch_id = variant.id, batch.id
    session.add(item)
    await session.flush()
    await receive_incoming(session, item.id, 3, False, user.id)
    await receive_incoming(session, item.id, 3, False, user.id)
    assert (await session.get(ProductVariant, variant.id)).stock_quantity == 3


@pytest.mark.asyncio
async def test_pending_dynamic_price_rejects_changed_fx(m2_session):
    session = m2_session
    user = User(
        full_name="Owner",
        username="fx-owner",
        email="fx-owner@example.test",
        password_hash="unused",
        role=Role(name="fx-owner-role"),
        password_changed_at=datetime.now(UTC),
    )
    session.add(user)
    await session.flush()
    product = Product(name="Radio", slug="radio", created_by=user.id)
    variant = ProductVariant(
        product=product, sku="RADIO", name="Default", attributes={}
    )
    session.add(variant)
    await session.flush()
    offer = PurchaseOffer(
        variant_id=variant.id, purchase_type="in_stock", created_by=user.id
    )
    session.add(offer)
    await session.flush()
    await set_manual_rate(session, "USD", Decimal(1500), "desk", user.id)
    await update_offer_price(
        session,
        offer.id,
        {
            "pricing_mode": "dynamic",
            "supplier_price": Decimal(10),
            "supplier_currency": "USD",
            "estimated_expenses": Decimal(0),
            "shipping_fee": Decimal(0),
        },
        user.id,
    )
    first_fingerprint = offer.pending_pricing_snapshot["fingerprint"]
    await set_manual_rate(session, "USD", Decimal(1520), "desk", user.id)
    with pytest.raises(ValueError, match="changed"):
        await approve_offer_price(session, offer.id, first_fingerprint, user.id)


@pytest.mark.asyncio
async def test_concurrent_adjustments_cannot_oversell(m2_schema, db_session_factory):
    async with db_session_factory() as session:
        user = User(
            full_name="Worker",
            username="concurrent-worker",
            email="concurrent-worker@example.test",
            password_hash="unused",
            role=Role(name="concurrent-role"),
            password_changed_at=datetime.now(UTC),
        )
        session.add(user)
        await session.flush()
        product = Product(name="Shoe", slug="shoe", created_by=user.id)
        variant = ProductVariant(
            product=product, sku="SHOE", name="Default", attributes={}, stock_quantity=1
        )
        session.add(variant)
        await session.commit()
        variant_id, actor_id = variant.id, user.id

    async def subtract(key):
        async with db_session_factory() as session:
            return await adjust_stock(
                session, variant_id, -1, "sale correction", key, actor_id
            )

    results = await asyncio.gather(
        subtract("one"), subtract("two"), return_exceptions=True
    )
    assert sum(result == 0 for result in results) == 1
    assert sum(isinstance(result, ValueError) for result in results) == 1
    async with db_session_factory() as session:
        assert (await session.get(ProductVariant, variant_id)).stock_quantity == 0


@pytest.mark.asyncio
async def test_m3_permission_provisioning_is_repeatable(m2_session):
    session = m2_session
    session.add_all(
        [Role(name="owner", permissions=[]), Role(name="worker", permissions=[])]
    )
    await session.commit()
    await provision_m3_permissions(session)
    await provision_m3_permissions(session)
    roles = (
        await session.scalars(select(Role).options(selectinload(Role.permissions)))
    ).all()
    grants = {
        role.name: {permission.code for permission in role.permissions}
        for role in roles
    }
    assert "pricing.update" in grants["owner"]
    assert "pricing.update" not in grants["worker"]
    assert "inventory.adjust" in grants["worker"]


@pytest.mark.asyncio
async def test_fx_audit_failure_rolls_back_rate(
    m2_schema, db_session_factory, monkeypatch
):
    async with db_session_factory() as session:
        user = User(
            full_name="Owner",
            username="rollback-owner",
            email="rollback-owner@example.test",
            password_hash="unused",
            role=Role(name="rollback-role"),
            password_changed_at=datetime.now(UTC),
        )
        session.add(user)
        await session.commit()
        actor_id = user.id

    async def audit_failure(*args, **kwargs):
        raise RuntimeError("audit unavailable")

    monkeypatch.setattr("app.modules.pricing.service.record_audit", audit_failure)
    async with db_session_factory() as session:
        with pytest.raises(RuntimeError, match="audit unavailable"):
            await set_manual_rate(session, "USD", Decimal(1500), "desk", actor_id)
    async with db_session_factory() as session:
        assert (await session.scalars(select(ExchangeRate))).all() == []
        assert await session.get(CurrencySettings, "USD") is None


@pytest.mark.asyncio
async def test_batch_close_does_not_guess_moq_qualification(m2_session):
    session = m2_session
    user = User(
        full_name="Worker",
        username="moq-worker",
        email="moq-worker@example.test",
        password_hash="unused",
        role=Role(name="moq-role"),
        password_changed_at=datetime.now(UTC),
    )
    session.add(user)
    await session.flush()
    batch = ProcurementBatch(
        reference="MOQ-CLOSE",
        name="Expired",
        shipping_method="sea",
        status="open",
        opens_at=datetime.now(UTC) - timedelta(days=2),
        closes_at=datetime.now(UTC) - timedelta(days=1),
        created_by=user.id,
    )
    campaign = MoqCampaign(
        batch=batch, name="Campaign", min_quantity=10, status="open", created_by=user.id
    )
    session.add(campaign)
    await session.flush()
    batch.closes_at = datetime.now(UTC) + timedelta(days=1)
    await session.flush()
    with pytest.raises(ValueError, match="expired"):
        await close_batch(session, batch.id, user.id)
    assert batch.status == "open"
    assert campaign.status == "open"
    batch.closes_at = datetime.now(UTC) - timedelta(days=1)
    await session.flush()
    await close_batch(session, batch.id, user.id)
    assert batch.status == "closed"
    assert campaign.status == "unsuccessful"
    assert campaign.finalized_quantity == 0
