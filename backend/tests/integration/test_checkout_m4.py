import asyncio
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from uuid import UUID

import jwt
import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from app.core.config import Settings
from app.db.session import get_db
from app.main import create_app
from app.modules.audit.models import AuditLog
from app.modules.catalogue.models import Product, ProductVariant
from app.modules.customers.models import Customer
from app.modules.identity.dependencies import current_user
from app.modules.identity.models import Permission, Role, User
from app.modules.offers.models import PurchaseOffer
from app.modules.orders.models import Order, OrderItem, PublicRateLimit
from app.modules.orders.schemas import OrderRequest, QuoteRequest
from app.modules.orders.service import (
    calculate_groups,
    clean_expired_rate_limits,
    create_orders,
    make_quote,
    release_expired_unpaid,
)
from app.modules.procurement.models import MoqCampaign, ProcurementBatch

pytest_plugins = ("tests.integration.m2_fixtures",)


@pytest.mark.asyncio
async def test_guest_checkout_reserves_stock_and_preserves_price(m2_session):
    session = m2_session
    user = User(
        full_name="Owner",
        username="m4-owner",
        email="owner@example.test",
        password_hash="unused",
        role=Role(name="m4-owner"),
        password_changed_at=datetime.now(UTC),
    )
    session.add(user)
    await session.flush()
    product = Product(name="Clock", slug="m4-clock", is_active=True, created_by=user.id)
    variant = ProductVariant(
        product=product,
        sku="M4-CLOCK",
        name="Black",
        attributes={"color": "black"},
        stock_quantity=2,
    )
    session.add(variant)
    await session.flush()
    offer = PurchaseOffer(
        variant_id=variant.id,
        purchase_type="in_stock",
        selling_price=Decimal("1200.00"),
        shipping_fee=Decimal("0.00"),
        is_active=True,
        created_by=user.id,
    )
    session.add(offer)
    await session.flush()

    app = create_app(
        Settings(
            database_url="",
            test_database_url="",
            jwt_secret="m4-test-secret" * 3,
            _env_file=None,
        )
    )

    async def db_override():
        yield session

    app.dependency_overrides[get_db] = db_override
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://testserver"
    ) as client:
        quote = await client.post(
            "/api/v1/checkout/quote",
            json={
                "items": [{"offer_id": str(offer.id), "quantity": 2}],
                "fulfilment_method": "pickup",
            },
        )
        assert quote.status_code == 200, quote.text
        assert quote.json()["groups"][0]["total_amount"] == "2400.00"
        payload = {
            "quote_token": quote.json()["quote_token"],
            "selected_groups": [quote.json()["groups"][0]["key"]],
            "customer": {
                "full_name": "Ada Obi",
                "phone_number": "08031234567",
                "email": "ada@example.com",
            },
            "idempotency_key": "guest-checkout-001",
        }
        created = await client.post("/api/v1/checkout/orders", json=payload)
        assert created.status_code == 201, created.text
        assert created.json()["orders"][0]["required_initial_payment"] == "2400.00"
        assert (
            await client.post("/api/v1/checkout/orders", json=payload)
        ).json() == created.json()
        changed_key = {**payload, "idempotency_key": "guest-checkout-002"}
        assert (
            await client.post("/api/v1/checkout/orders", json=changed_key)
        ).status_code == 409
        changed_payload = {**payload, "customer_note": "different"}
        assert (
            await client.post("/api/v1/checkout/orders", json=changed_payload)
        ).status_code == 409
        good_tracking = await client.post(
            "/api/v1/orders/track",
            json={
                "reference": created.json()["orders"][0]["reference"],
                "phone_number": "+2348031234567",
            },
        )
        assert good_tracking.status_code == 200
        assert good_tracking.json()["total_amount"] == "2400.00"
        assert "customer_email" not in good_tracking.json()
        bad_tracking = await client.post(
            "/api/v1/orders/track",
            json={
                "reference": created.json()["orders"][0]["reference"],
                "phone_number": "+2348031234568",
            },
        )
        assert bad_tracking.status_code == 404

    order = await session.scalar(select(Order))
    item = await session.scalar(select(OrderItem))
    assert order.status == "pending"
    assert item.unit_price == Decimal("1200.00")
    assert item.reservation_status == "reserved"
    assert variant.stock_quantity == 0
    order.quote_expires_at = datetime.now(UTC) - timedelta(seconds=1)
    await session.flush()
    assert await release_expired_unpaid(session) == 1
    assert await release_expired_unpaid(session) == 0
    assert variant.stock_quantity == 2
    assert item.reservation_status == "released"
    audits = (
        await session.scalars(select(AuditLog).where(AuditLog.entity_type == "orders"))
    ).all()
    assert {audit.action for audit in audits} == {"orders.create", "orders.expire"}
    assert all(
        "0803" not in str(audit.new_values)
        and "ada@example.com" not in str(audit.new_values)
        for audit in audits
    )


@pytest.mark.asyncio
async def test_public_quote_rate_limit_is_durable_and_returns_retry_after(m2_session):
    app = create_app(
        Settings(
            database_url="",
            test_database_url="",
            jwt_secret="x" * 32,
            quote_rate_limit_per_minute=1,
            tracking_rate_limit_per_15_minutes=2,
            _env_file=None,
        )
    )

    async def db_override():
        yield m2_session

    app.dependency_overrides[get_db] = db_override
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://testserver"
    ) as client:
        payload = {
            "items": [
                {"offer_id": "00000000-0000-0000-0000-000000000001", "quantity": 1}
            ],
            "fulfilment_method": "pickup",
        }
        first = await client.post("/api/v1/checkout/quote", json=payload)
        assert first.status_code == 409
        second = await client.post("/api/v1/checkout/quote", json=payload)
        assert second.status_code == 429
        assert int(second.headers["Retry-After"]) > 0
        proof = {"reference": "A" * 32, "phone_number": "08031234567"}
        assert (
            await client.post("/api/v1/orders/track", json=proof)
        ).status_code == 404
        assert (
            await client.post("/api/v1/orders/track", json=proof)
        ).status_code == 404
        limited = await client.post("/api/v1/orders/track", json=proof)
        assert limited.status_code == 429
        assert int(limited.headers["Retry-After"]) > 0
    keys = (await m2_session.scalars(select(PublicRateLimit.key))).all()
    assert len(keys) == 2
    assert all("0803" not in key and "testserver" not in key for key in keys)
    assert (
        await clean_expired_rate_limits(
            m2_session, now=datetime.now(UTC) + timedelta(days=1)
        )
        == 2
    )


@pytest.mark.asyncio
@pytest.mark.parametrize("initial_stock", [1, 2])
async def test_concurrent_checkout_preserves_stock_and_customer_identity(
    m2_schema, db_session_factory, initial_stock
):
    async with db_session_factory() as session:
        user = User(
            full_name="Owner",
            username="race-owner",
            email="race@example.test",
            password_hash="unused",
            role=Role(name="race-owner"),
            password_changed_at=datetime.now(UTC),
        )
        session.add(user)
        await session.flush()
        product = Product(
            name="Clock", slug="race-clock", is_active=True, created_by=user.id
        )
        variant = ProductVariant(
            product=product,
            sku="RACE-CLOCK",
            name="Default",
            attributes={},
            stock_quantity=initial_stock,
        )
        session.add(variant)
        await session.flush()
        offer = PurchaseOffer(
            variant_id=variant.id,
            purchase_type="in_stock",
            selling_price=Decimal("100.00"),
            shipping_fee=Decimal(0),
            is_active=True,
            created_by=user.id,
        )
        session.add(offer)
        await session.commit()
        offer_id, variant_id = offer.id, variant.id

    app = create_app(
        Settings(
            database_url="", test_database_url="", jwt_secret="x" * 32, _env_file=None
        )
    )

    async def db_override():
        async with db_session_factory() as session:
            yield session

    app.dependency_overrides[get_db] = db_override
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://testserver"
    ) as client:
        quoted = await client.post(
            "/api/v1/checkout/quote",
            json={
                "items": [{"offer_id": str(offer_id), "quantity": 1}],
                "fulfilment_method": "pickup",
            },
        )
        assert quoted.status_code == 200, quoted.text
        base = {
            "quote_token": quoted.json()["quote_token"],
            "selected_groups": ["in_stock"],
            "customer": {
                "full_name": "Ada Obi",
                "phone_number": "08031234567",
                "email": "ada@example.com",
            },
        }
        responses = await asyncio.gather(
            *[
                client.post(
                    "/api/v1/checkout/orders",
                    json={**base, "idempotency_key": f"race-checkout-{number}"},
                )
                for number in (1, 2)
            ]
        )
        assert sorted(response.status_code for response in responses) == (
            [201, 409] if initial_stock == 1 else [201, 201]
        )
    async with db_session_factory() as session:
        assert (await session.get(ProductVariant, variant_id)).stock_quantity == 0
        assert (
            await session.scalar(select(func.count()).select_from(Order))
            == initial_stock
        )
        assert await session.scalar(select(func.count()).select_from(Customer)) == 1


@pytest.mark.asyncio
async def test_catalogue_to_checkout_to_admin_order_via_apis(m2_session):
    session = m2_session
    role = Role(
        name="owner",
        permissions=[
            Permission(code=code)
            for code in (
                "categories.manage",
                "products.create",
                "products.publish",
                "variants.manage",
                "inventory.adjust",
                "offers.create",
                "offers.activate",
                "pricing.update",
                "pricing.approve",
                "orders.read",
            )
        ],
    )
    user = User(
        full_name="Owner",
        username="api-owner",
        email="api-owner@example.test",
        password_hash="unused",
        role=role,
        password_changed_at=datetime.now(UTC),
    )
    session.add(user)
    await session.flush()
    app = create_app(
        Settings(
            database_url="", test_database_url="", jwt_secret="x" * 32, _env_file=None
        )
    )

    async def db_override():
        yield session

    async def user_override():
        return user

    app.dependency_overrides[get_db] = db_override
    app.dependency_overrides[current_user] = user_override
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://testserver"
    ) as client:
        category = await client.post(
            "/api/v1/admin/categories", json={"name": "Clocks", "slug": "clocks"}
        )
        assert category.status_code == 201, category.text
        product = await client.post(
            "/api/v1/admin/products",
            json={
                "name": "Desk Clock",
                "slug": "desk-clock",
                "category_id": category.json()["id"],
            },
        )
        assert product.status_code == 201, product.text
        product_id = product.json()["id"]
        variant = await client.post(
            f"/api/v1/admin/products/{product_id}/variants",
            json={
                "sku": "DESK-BLACK",
                "name": "Black",
                "attributes": {"color": "black"},
            },
        )
        assert variant.status_code == 201, variant.text
        variant_id = variant.json()["id"]
        stock = await client.post(
            f"/api/v1/admin/inventory/{variant_id}/adjustments",
            headers={"Idempotency-Key": "api-stock-1"},
            json={"quantity_change": 2, "reason": "initial count"},
        )
        assert stock.status_code == 200, stock.text
        offer = await client.post(
            "/api/v1/admin/offers",
            json={"variant_id": variant_id, "purchase_type": "in_stock"},
        )
        assert offer.status_code == 201, offer.text
        offer_id = offer.json()["id"]
        price = await client.patch(
            f"/api/v1/admin/offers/{offer_id}/pricing",
            json={"pricing_mode": "fixed", "selling_price": "1500.00"},
        )
        assert price.status_code == 200, price.text
        approved = await client.post(
            f"/api/v1/admin/offers/{offer_id}/pricing/approve",
            json={
                "expected_fingerprint": price.json()["pending_pricing_snapshot"][
                    "fingerprint"
                ]
            },
        )
        assert approved.status_code == 200, approved.text
        assert (
            await client.patch(
                f"/api/v1/admin/offers/{offer_id}/status", json={"is_active": True}
            )
        ).status_code == 200
        assert (
            await client.patch(
                f"/api/v1/admin/products/{product_id}/status", json={"is_active": True}
            )
        ).status_code == 200
        quoted = await client.post(
            "/api/v1/checkout/quote",
            json={
                "items": [{"offer_id": offer_id, "quantity": 1}],
                "fulfilment_method": "pickup",
            },
        )
        assert quoted.status_code == 200, quoted.text
        expired_claims = jwt.decode(
            quoted.json()["quote_token"], "x" * 32, algorithms=["HS256"]
        )
        expired_claims["exp"] = int(
            (datetime.now(UTC) - timedelta(seconds=1)).timestamp()
        )
        expired_token = jwt.encode(expired_claims, "x" * 32, algorithm="HS256")
        rejected = await client.post(
            "/api/v1/checkout/orders",
            json={
                "quote_token": expired_token,
                "selected_groups": ["in_stock"],
                "customer": {
                    "full_name": "Ada Obi",
                    "phone_number": "08031234567",
                    "email": "ada@example.com",
                },
                "idempotency_key": "expired-quote-1",
            },
        )
        assert rejected.status_code == 409
        offer_row = await session.get(PurchaseOffer, UUID(offer_id))
        offer_row.selling_price = Decimal("1600.00")
        await session.flush()
        changed = await client.post(
            "/api/v1/checkout/orders",
            json={
                "quote_token": quoted.json()["quote_token"],
                "selected_groups": ["in_stock"],
                "customer": {
                    "full_name": "Ada Obi",
                    "phone_number": "08031234567",
                    "email": "ada@example.com",
                },
                "idempotency_key": "changed-price-1",
            },
        )
        assert changed.status_code == 409
        quoted = await client.post(
            "/api/v1/checkout/quote",
            json={
                "items": [{"offer_id": offer_id, "quantity": 1}],
                "fulfilment_method": "pickup",
            },
        )
        assert quoted.status_code == 200
        ordered = await client.post(
            "/api/v1/checkout/orders",
            json={
                "quote_token": quoted.json()["quote_token"],
                "selected_groups": ["in_stock"],
                "customer": {
                    "full_name": "Ada Obi",
                    "phone_number": "08031234567",
                    "email": "ada@example.com",
                },
                "idempotency_key": "api-checkout-1",
            },
        )
        assert ordered.status_code == 201, ordered.text
        offer_row.selling_price = Decimal("1800.00")
        await session.flush()
        order_id = ordered.json()["orders"][0]["id"]
        detail = await client.get(f"/api/v1/admin/orders/{order_id}")
        assert detail.status_code == 200, detail.text
        assert detail.json()["total_amount"] == "1600.00"
        assert detail.json()["items"][0]["sku"] == "DESK-BLACK"


@pytest.mark.asyncio
async def test_checkout_separates_stock_preorder_and_moq_with_server_deposits(
    m2_session, monkeypatch
):
    session = m2_session
    user = User(
        full_name="Owner",
        username="groups-owner",
        email="groups@example.test",
        password_hash="unused",
        role=Role(name="groups-owner"),
        password_changed_at=datetime.now(UTC),
    )
    session.add(user)
    await session.flush()
    product = Product(
        name="Lamp", slug="groups-lamp", is_active=True, created_by=user.id
    )
    variant = ProductVariant(
        product=product,
        sku="GROUPS-LAMP",
        name="Default",
        attributes={},
        stock_quantity=3,
    )
    session.add(variant)
    await session.flush()
    batch = ProcurementBatch(
        reference="GROUP-BATCH",
        name="Group batch",
        shipping_method="sea",
        status="open",
        closes_at=datetime.now(UTC) + timedelta(days=1),
        created_by=user.id,
    )
    session.add(batch)
    await session.flush()
    campaign = MoqCampaign(
        batch_id=batch.id,
        name="Group deal",
        min_quantity=5,
        status="open",
        created_by=user.id,
    )
    session.add(campaign)
    await session.flush()
    stock = PurchaseOffer(
        variant_id=variant.id,
        purchase_type="in_stock",
        selling_price=Decimal("100.00"),
        shipping_fee=Decimal(0),
        is_active=True,
        created_by=user.id,
    )
    preorder = PurchaseOffer(
        variant_id=variant.id,
        purchase_type="preorder",
        batch_id=batch.id,
        selling_price=Decimal("80.00"),
        shipping_fee=Decimal("10.00"),
        is_active=True,
        created_by=user.id,
    )
    moq = PurchaseOffer(
        variant_id=variant.id,
        purchase_type="moq",
        batch_id=batch.id,
        moq_campaign_id=campaign.id,
        selling_price=Decimal("70.00"),
        shipping_fee=Decimal("10.00"),
        is_active=True,
        created_by=user.id,
    )
    session.add_all([stock, preorder, moq])
    await session.flush()
    request = QuoteRequest.model_validate(
        {
            "items": [
                {"offer_id": str(offer.id), "quantity": 1}
                for offer in (stock, preorder, moq)
            ],
            "fulfilment_method": "delivery",
        }
    )
    groups = await calculate_groups(session, request)
    assert {group["key"] for group in groups} == {
        "in_stock",
        f"preorder:{batch.id}",
        f"moq:{campaign.id}",
    }
    assert {
        group["purchase_type"]: group["required_initial_payment"] for group in groups
    } == {"in_stock": "100.00", "preorder": "45.00", "moq": "40.00"}
    assert all(group["fulfilment_method"] == "delivery" for group in groups)
    assert all(
        group["shipping_method"] == "sea"
        for group in groups
        if group["purchase_type"] != "in_stock"
    )
    variant_id = variant.id
    await session.commit()
    quote = await make_quote(session, request, "x" * 32)
    moq.selling_price = Decimal("75.00")
    await session.flush()
    selected = OrderRequest.model_validate(
        {
            "quote_token": quote["quote_token"],
            "selected_groups": ["in_stock"],
            "customer": {
                "full_name": "Ada Obi",
                "phone_number": "08031234567",
                "email": "ada@example.com",
            },
            "idempotency_key": "selected-group-1",
        }
    )
    assert len((await create_orders(session, selected, "x" * 32))["orders"]) == 1
    assert (await session.get(ProductVariant, variant_id)).stock_quantity == 2
    quote = await make_quote(session, request, "x" * 32)
    submission = OrderRequest.model_validate(
        {
            "quote_token": quote["quote_token"],
            "selected_groups": [group["key"] for group in groups],
            "customer": {
                "full_name": "Ada Obi",
                "phone_number": "08031234567",
                "email": "ada@example.com",
            },
            "idempotency_key": "rollback-groups-1",
        }
    )
    monkeypatch.setattr(
        "app.modules.orders.service.secrets.token_hex", lambda size: "A" * 32
    )
    with pytest.raises(IntegrityError):
        await create_orders(session, submission, "x" * 32)
    await session.rollback()
    assert await session.scalar(select(func.count()).select_from(Order)) == 1
    assert (await session.get(ProductVariant, variant_id)).stock_quantity == 2
