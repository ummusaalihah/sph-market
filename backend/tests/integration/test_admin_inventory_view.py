from datetime import UTC, datetime, timedelta

import pytest
from httpx import ASGITransport, AsyncClient

from app.core.config import Settings
from app.db.session import get_db
from app.main import create_app
from app.modules.identity.dependencies import current_user
from app.modules.identity.models import Permission, Role, User
from app.modules.inventory.models import IncomingStock
from app.modules.procurement.models import ProcurementBatch
from tests.integration.test_payments_m5 import pending_stock_order

pytest_plugins = ("tests.integration.m2_fixtures",)


@pytest.mark.asyncio
async def test_inventory_returns_named_variant_and_actual_pending_reservation(
    m2_session,
):
    order, _, variant, _ = await pending_stock_order(m2_session)
    reader = User(
        full_name="Inventory reader",
        username="inventory-reader",
        email="inventory-reader@example.test",
        password_hash="unused",
        role=Role(
            name="inventory-reader", permissions=[Permission(code="inventory.read")]
        ),
        password_changed_at=datetime.now(UTC),
    )
    m2_session.add(reader)
    await m2_session.flush()
    batch = ProcurementBatch(
        reference="INV-BATCH",
        name="Incoming clocks",
        shipping_method="sea",
        closes_at=datetime.now(UTC) + timedelta(days=1),
        created_by=reader.id,
    )
    m2_session.add(batch)
    await m2_session.flush()
    m2_session.add(
        IncomingStock(
            variant_id=variant.id,
            batch_id=batch.id,
            expected_quantity=4,
            created_by=reader.id,
        )
    )
    await m2_session.flush()
    app = create_app(
        Settings(
            database_url="", test_database_url="", jwt_secret="x" * 32, _env_file=None
        )
    )

    async def db_override():
        yield m2_session

    async def user_override():
        return reader

    app.dependency_overrides[get_db] = db_override
    app.dependency_overrides[current_user] = user_override
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://testserver"
    ) as client:
        stock = await client.get("/api/v1/admin/inventory")
        assert stock.status_code == 200, stock.text
        row = next(
            item for item in stock.json() if item["variant_id"] == str(variant.id)
        )
        assert (row["product_name"], row["variant_name"], row["sku"]) == (
            "Clock",
            "Black",
            "PAYMENT-CLOCK",
        )
        assert row["available_quantity"] == 0
        assert row["reserved_quantity"] == 1
        detail = await client.get(f"/api/v1/admin/inventory/{variant.id}")
        assert detail.status_code == 200, detail.text
        assert detail.json()["reserved_quantity"] == 1
        assert detail.json()["incoming_quantity"] == 4
        incoming = await client.get("/api/v1/admin/inventory/incoming")
        assert incoming.status_code == 200, incoming.text
        assert incoming.json()[0]["batch_reference"] == "INV-BATCH"
        assert incoming.json()[0]["product_name"] == "Clock"
    assert order.status == "pending"
