from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest
from httpx import ASGITransport, AsyncClient

from app.core.config import Settings
from app.db.session import get_db
from app.main import create_app
from app.modules.catalogue.models import Product, ProductVariant
from app.modules.offers.models import PurchaseOffer
from app.modules.procurement.models import ProcurementBatch
from tests.integration.test_payments_m5 import pending_stock_order

pytest_plugins = ("tests.integration.m2_fixtures",)


@pytest.mark.asyncio
async def test_public_catalogue_filters_and_sorts_eligible_offer_prices(m2_session):
    _, _, variant, _ = await pending_stock_order(m2_session)
    variant.stock_quantity = 2
    first = await m2_session.get(Product, variant.product_id)
    second = Product(name="Lamp", slug="store-lamp", is_active=True, created_by=first.created_by)
    other_variant = ProductVariant(product=second, sku="STORE-LAMP", name="Standard", attributes={}, stock_quantity=2)
    m2_session.add(other_variant)
    await m2_session.flush()
    m2_session.add(PurchaseOffer(variant_id=other_variant.id, purchase_type="in_stock", selling_price=Decimal("50.00"), is_active=True, created_by=first.created_by))
    batch = ProcurementBatch(reference="STORE-BATCH", name="Store batch", shipping_method="sea", status="open", closes_at=datetime.now(UTC) + timedelta(days=2), estimated_arrival_at=datetime.now(UTC) + timedelta(days=30), created_by=first.created_by)
    m2_session.add(batch)
    await m2_session.flush()
    m2_session.add(PurchaseOffer(variant_id=variant.id, purchase_type="preorder", batch_id=batch.id, selling_price=Decimal("80.00"), is_active=True, created_by=first.created_by))
    await m2_session.flush()
    app = create_app(Settings(database_url="", test_database_url="", jwt_secret="x" * 32, _env_file=None))

    async def db_override():
        yield m2_session

    app.dependency_overrides[get_db] = db_override
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://testserver") as client:
        result = await client.get("/api/v1/products?purchase_type=in_stock&availability=available&min_price=40&max_price=100&sort=price_asc")
        assert result.status_code == 200, result.text
        assert [item["slug"] for item in result.json()["items"]] == ["store-lamp", "payment-clock"]
        detail = await client.get("/api/v1/products/store-lamp")
        assert detail.status_code == 200, detail.text
        assert detail.json()["offers"][0]["shipping_method"] is None
        assert detail.json()["offers"][0]["moq_qualification_mode"] is None
        preorder = await client.get("/api/v1/products/payment-clock")
        preorder_offer = next(offer for offer in preorder.json()["offers"] if offer["purchase_type"] == "preorder")
        assert preorder_offer["shipping_method"] == "sea"
        assert preorder_offer["closes_at"] is not None
        unavailable = await client.get("/api/v1/products?availability=unavailable")
        assert unavailable.status_code == 200, unavailable.text
        assert unavailable.json()["total"] == 0
        invalid = await client.get("/api/v1/products?min_price=101&max_price=100")
        assert invalid.status_code == 422
