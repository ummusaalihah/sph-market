from datetime import UTC, datetime, timedelta
from decimal import Decimal
from io import BytesIO
from uuid import UUID, uuid4

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from PIL import Image
from sqlalchemy import select
from sqlalchemy.orm import selectinload

from app.core.config import Settings
from app.db.session import get_db
from app.main import create_app
from app.modules.catalogue.models import ProductVariant
from app.modules.identity.dependencies import current_user
from app.modules.identity.models import Permission, Role, User
from app.modules.offers.models import PurchaseOffer
from app.modules.pricing.models import CurrencySettings
from app.modules.pricing.service import set_manual_rate
from app.modules.procurement.models import ProcurementBatch
from tests.integration.test_admin_image_upload import FakeImageStore

pytest_plugins = ("tests.integration.m2_fixtures",)
pytestmark = pytest.mark.asyncio


@pytest_asyncio.fixture
async def editor(m2_session):
    codes = """categories.manage products.create products.update products.read products.publish
    variants.manage product_images.manage offers.create offers.read offers.activate
    orders.create pricing.update pricing.approve batches.create moq_campaigns.manage inventory.read"""
    owner = User(
        full_name="Synthetic Owner",
        username="pipeline",
        email="pipeline@example.test",
        password_hash="unused",
        password_changed_at=datetime.now(UTC),
        role=Role(
            name="owner", permissions=[Permission(code=c) for c in codes.split()]
        ),
    )
    m2_session.add(owner)
    await m2_session.commit()
    actor = owner.id
    app = create_app(
        Settings(
            database_url="", test_database_url="", jwt_secret="x" * 32, _env_file=None
        )
    )
    store = FakeImageStore()
    app.state.image_store = store

    async def user():
        return await m2_session.scalar(
            select(User)
            .options(selectinload(User.role).selectinload(Role.permissions))
            .where(User.id == actor)
        )

    async def db():
        yield m2_session

    app.dependency_overrides[current_user] = user
    app.dependency_overrides[get_db] = db
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://testserver/api/v1/"
    ) as client:
        category = await client.post(
            "admin/categories", json={"name": "Drinkware", "slug": "drinkware"}
        )
        body = {
            "name": "Premium Insulated Stainless Steel Tumbler 1.2L",
            "slug": "tumbler",
            "category_id": category.json()["id"],
        }
        draft = await client.post("admin/products", json=body)
        assert draft.status_code == 201 and not draft.json()["is_active"]
        path = "admin/products/" + draft.json()["id"]
        variant = await client.post(
            path + "/variants",
            json={
                "name": "Midnight Black",
                "sku": "TMB-1200-BLK",
                "attributes": {"color": "Midnight Black", "size": "1.2L"},
            },
        )
        assert variant.status_code == 201
        yield client, path, variant.json()["id"], store, actor


async def test_tumbler_price_and_publication(editor, m2_session):
    c, path, v, _, actor = editor
    assert not (await c.get(path + "/readiness")).json()["ready"]
    assert (await c.get("products/tumbler")).status_code == 404
    offer = (
        await c.post(
            "admin/offers", json={"variant_id": v, "purchase_type": "in_stock"}
        )
    ).json()
    url = "admin/offers/" + offer["id"]
    payload = {
        "pricing_mode": "fixed",
        "selling_price": "10000",
        "shipping_fee": "1000",
        "supplier_price": None,
        "supplier_currency": None,
        "estimated_expenses": "0.00",
        "markup_percentage": None,
    }
    bad = await c.post(url + "/price-preview", json=payload)
    assert bad.status_code == 422
    assert "In-stock" in bad.json()["error"]["details"]["shipping_fee"]
    assert bad.headers["x-request-id"] == bad.json()["error"]["request_id"]
    for value in ("0", "1.234", "NaN", 10000):
        invalid = await c.post(
            url + "/price-preview",
            json={**payload, "shipping_fee": "0", "selling_price": value},
        )
        assert invalid.status_code == 422
        assert invalid.json()["error"]["details"][0]["loc"][-1] == "selling_price"
    payload["shipping_fee"] = "0.00"
    preview = (await c.post(url + "/price-preview", json=payload)).json()
    assert preview["breakdown"]["unit_total"] == "10000.00"
    payload["expected_fingerprint"] = preview["fingerprint"]
    assert (
        await c.patch(url + "/pricing", json={**payload, "selling_price": "10001"})
    ).status_code == 422
    pending = (await c.patch(url + "/pricing", json=payload)).json()
    assert pending["pending_price"] == "10000.00"
    assert not (await c.get(path + "/readiness")).json()["ready"]
    approved = await c.post(
        url + "/pricing/approve", json={"expected_fingerprint": preview["fingerprint"]}
    )
    assert approved.status_code == 200
    variant = await m2_session.get(ProductVariant, UUID(v))
    variant.stock_quantity = 3
    await m2_session.commit()
    assert (await c.patch(url + "/status", json={"is_active": True})).status_code == 200
    assert (
        await c.patch(path + "/status", json={"is_active": True})
    ).status_code == 200
    assert (await c.get("products/tumbler")).json()["offers"][0][
        "selling_price"
    ] == "10000.00"
    await set_manual_rate(m2_session, "USD", Decimal(1600), "Test rate", actor)
    dynamic = await c.post(
        url + "/price-preview",
        json={
            "pricing_mode": "dynamic",
            "supplier_currency": "USD",
            "supplier_price": "5",
            "estimated_expenses": "1000",
            "markup_percentage": "20",
        },
    )
    assert dynamic.json()["breakdown"]["unit_total"] == "10800.00"
    assert (
        await c.patch(path + "/status", json={"is_active": False})
    ).status_code == 200
    assert (await c.get("admin/products?publication=inactive")).json()["total"] == 1


async def test_catalogue_conflicts_edit_and_search(editor):
    c, path, v, _, _ = editor
    duplicate = await c.post(
        "admin/products", json={"name": "Other", "slug": "tumbler"}
    )
    assert (
        duplicate.status_code == 409 and "slug" in duplicate.json()["error"]["details"]
    )
    duplicate = await c.post(
        path + "/variants",
        json={"name": "Pink", "sku": "TMB-1200-BLK", "attributes": {"color": "pink"}},
    )
    assert (
        duplicate.status_code == 409 and "sku" in duplicate.json()["error"]["details"]
    )
    assert (
        await c.post(path + "/variants", json={"name": "Default", "sku": "STANDARD"})
    ).status_code == 201
    result = await c.patch(
        "admin/variants/" + v, json={"is_active": False, "name": "Black"}
    )
    assert result.status_code == 200
    restored = (await c.get(path)).json()
    assert len(restored["variants"]) == 2 and not restored["variants"][0]["is_active"]
    listing = await c.get(
        "admin/products",
        params={
            "search": "1200-blk",
            "category_id": restored["category_id"],
            "publication": "draft",
            "limit": 1,
        },
    )
    assert listing.json()["total"] == 1


async def test_offer_selection_is_atomic_and_rejects_expiry(editor, m2_session):
    c, _, v, _, _ = editor
    batch = (
        await c.post(
            "admin/batches",
            json={
                "name": "Winter",
                "shipping_method": "air",
                "closes_at": (datetime.now(UTC) + timedelta(days=1)).isoformat(),
            },
        )
    ).json()
    stock = {"variant_id": v, "purchase_type": "in_stock"}
    preorder = {"variant_id": v, "purchase_type": "preorder", "batch_id": batch["id"]}
    rows = [stock, preorder]
    for mode in ("pooled", "single_buyer"):
        campaign = await c.post(
            "admin/moq-campaigns",
            json={
                "batch_id": batch["id"],
                "name": mode,
                "min_quantity": 10,
                "qualification_mode": mode,
            },
        )
        rows.append(
            {
                **preorder,
                "purchase_type": "moq",
                "moq_campaign_id": campaign.json()["id"],
            }
        )
    assert (await c.post("admin/offers", json=[stock, stock])).status_code == 409
    assert (await c.get("admin/offers")).json()["total"] == 0
    result = await c.post("admin/offers", json=rows)
    assert result.status_code == 201 and len(result.json()) == 4
    assert (await c.post("admin/offers", json=stock)).status_code == 409
    listing = (await c.get("admin/products?purchase_option=single_buyer")).json()
    assert set(listing["items"][0]["purchase_options"]) == {
        "in_stock",
        "preorder",
        "pooled",
        "single_buyer",
    }
    entity = await m2_session.get(ProcurementBatch, UUID(batch["id"]))
    entity.closes_at = datetime.now(UTC) - timedelta(seconds=1)
    await m2_session.commit()
    assert (
        "closed"
        in (await c.post("admin/offers", json=preorder)).json()["error"]["message"]
    )


async def test_retry_image_association_order_and_storage_error(editor):
    c, path, v, store, _ = editor
    data = BytesIO()
    Image.new("RGB", (2, 2), "blue").save(data, "PNG")

    async def upload(key):
        return await c.post(
            path + "/images/upload",
            files={"file": ("blue.png", data.getvalue(), "image/png")},
            data={"upload_id": key},
        )

    one, two = str(uuid4()), str(uuid4())
    for key in (one, one, two):
        assert (await upload(key)).status_code == 201
    assert len(store.uploaded) == 2
    assert (
        await c.patch(
            "admin/images/" + two, json={"variant_id": v, "alt_text": "Black tumbler"}
        )
    ).status_code == 200
    assert (
        await c.patch(path + "/images/order", json={"image_ids": [two, one]})
    ).status_code == 200
    cover = (await c.get(path)).json()["images"][0]
    assert cover["id"] == two and cover["variant_id"] == v

    async def failed(*args):
        raise OSError("private storage error")

    store.put = failed
    error = await upload(str(uuid4()))
    assert error.status_code == 502 and "private" not in error.text
    assert len((await c.get(path)).json()["images"]) == 2


async def test_expired_preorder_blocks_checkout_and_assisted_orders_but_keeps_stock(
    editor, m2_session
):
    client, path, v, _, actor = editor
    batch = ProcurementBatch(
        name="Tumbler flight",
        reference="AIR-1",
        shipping_method="air",
        status="open",
        closes_at=datetime.now(UTC) + timedelta(days=1),
        created_by=actor,
    )
    variant = await m2_session.get(ProductVariant, UUID(v))
    variant.stock_quantity = 5
    m2_session.add(batch)
    await m2_session.flush()
    stock, preorder = [
        PurchaseOffer(
            variant_id=variant.id,
            purchase_type=kind,
            batch_id=batch_id,
            selling_price=Decimal(10000),
            shipping_fee=Decimal(fee),
            created_by=actor,
            is_active=True,
        )
        for kind, batch_id, fee in [("in_stock", None, 0), ("preorder", batch.id, 1000)]
    ]
    m2_session.add_all([stock, preorder])
    await m2_session.commit()
    assert (
        await client.patch(path + "/status", json={"is_active": True})
    ).status_code == 200
    body = {
        "items": [{"offer_id": str(preorder.id), "quantity": 1}],
        "fulfilment_method": "pickup",
    }
    quote = (await client.post("checkout/quote", json=body)).json()
    assert quote["groups"][0]["total_amount"] == "11000.00"
    batch.closes_at = datetime.now(UTC) - timedelta(seconds=1)
    await m2_session.commit()
    assert (await client.post("checkout/quote", json=body)).status_code == 409
    order = {
        "quote_token": quote["quote_token"],
        "selected_groups": [quote["groups"][0]["key"]],
        "customer": {
            "full_name": "Synthetic Buyer",
            "phone_number": "+2348000000000",
            "email": "buyer@example.test",
        },
        "idempotency_key": "synthetic-expired",
    }
    for endpoint in ("checkout/orders", "admin/orders"):
        result = await client.post(endpoint, json=order)
        assert result.status_code == 409
        assert "closed" in result.json()["error"]["message"]
    public = (await client.get("products/tumbler")).json()
    assert [o["id"] for o in public["offers"]] == [str(stock.id)]
    assert (await client.get(path + "/readiness")).json()["eligible_offer_count"] == 1


async def test_approval_requires_owner_permission(editor, m2_session):
    client, _, v, _, actor = editor
    owner = await m2_session.get(User, actor)
    owner.role.permissions = [
        p for p in owner.role.permissions if p.code != "pricing.approve"
    ]
    await m2_session.commit()
    offer = await client.post(
        "admin/offers", json={"variant_id": v, "purchase_type": "in_stock"}
    )
    path = "admin/offers/" + offer.json()["id"] + "/pricing"
    saved = await client.patch(
        path, json={"pricing_mode": "fixed", "selling_price": "10000"}
    )
    fingerprint = saved.json()["pending_pricing_snapshot"]["fingerprint"]
    result = await client.post(
        path + "/approve", json={"expected_fingerprint": fingerprint}
    )
    assert result.status_code == 403


async def test_stale_automatic_fx_blocks_preview_and_save(editor, m2_session):
    client, _, variant, _, actor = editor
    rate = await set_manual_rate(m2_session, "USD", Decimal(1600), "Fixture", actor)
    config = await m2_session.get(CurrencySettings, "USD")
    config.update_mode = "automatic"
    rate.source_type = "automatic"
    rate.effective_at = datetime.now(UTC) - timedelta(days=1)
    await m2_session.commit()
    offer = await client.post(
        "admin/offers", json={"variant_id": variant, "purchase_type": "in_stock"}
    )
    url = "admin/offers/" + offer.json()["id"]
    body = {
        "pricing_mode": "dynamic",
        "supplier_price": "5.00",
        "supplier_currency": "USD",
    }
    for attempt in [
        await client.post(url + "/price-preview", json=body),
        await client.patch(url + "/pricing", json=body),
    ]:
        assert attempt.status_code == 422
        assert "stale" in attempt.json()["error"]["message"]


async def test_historical_variant_and_price_survive_edits(editor, m2_session):
    client, path, v, _, actor = editor
    variant = await m2_session.get(ProductVariant, UUID(v))
    variant.stock_quantity = 3
    offer = PurchaseOffer(
        variant_id=variant.id,
        purchase_type="in_stock",
        selling_price=Decimal(10000),
        created_by=actor,
        is_active=True,
    )
    m2_session.add(offer)
    await m2_session.commit()
    assert (
        await client.patch(path + "/status", json={"is_active": True})
    ).status_code == 200
    quote = (
        await client.post(
            "checkout/quote",
            json={
                "items": [{"offer_id": str(offer.id), "quantity": 1}],
                "fulfilment_method": "pickup",
            },
        )
    ).json()
    customer = {
        "full_name": "Synthetic Buyer",
        "phone_number": "+2348000000000",
        "email": "buyer@example.test",
    }
    result = await client.post(
        "checkout/orders",
        json={
            "quote_token": quote["quote_token"],
            "selected_groups": ["in_stock"],
            "customer": customer,
            "idempotency_key": "historical-stock",
        },
    )
    assert result.status_code == 201
    reference = result.json()["orders"][0]["reference"]
    assert (
        await client.patch(
            "admin/variants/" + v,
            json={"name": "Renamed", "sku": "NEW-SKU", "is_active": False},
        )
    ).status_code == 200
    tracked = await client.post(
        "orders/track",
        json={"reference": reference, "phone_number": customer["phone_number"]},
    )
    item = tracked.json()["items"][0]
    assert item["sku"] == "TMB-1200-BLK"
    assert item["variant_name"] == "Midnight Black"
    assert item["unit_price"] == "10000.00"
    assert (await client.get(path)).json()["variants"][0]["id"] == v


async def test_removal_keeps_shared_storage_object(editor):
    client, path, _, store, _ = editor
    key = "products/shared/test.png"
    payload = {"storage_key": key, "image_url": store.public_url(key)}
    first = await client.post(path + "/images", json=payload)
    second = await client.post(path + "/images", json=payload)
    assert first.status_code == second.status_code == 201
    assert (
        await client.delete("admin/images/" + first.json()["id"])
    ).status_code == 204
    assert not store.deleted
    assert (
        await client.delete("admin/images/" + second.json()["id"])
    ).status_code == 204
    assert store.deleted == [key]
