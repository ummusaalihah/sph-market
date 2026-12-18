from datetime import UTC, datetime
from decimal import Decimal

import pytest
from httpx import ASGITransport, AsyncClient

from app.core.config import Settings
from app.db.session import get_db
from app.main import create_app
from app.modules.identity.dependencies import current_user
from app.modules.identity.models import Permission, Role, User
from app.modules.payments.models import Payment
from tests.integration.test_payments_m5 import pending_stock_order

pytest_plugins = ("tests.integration.m2_fixtures",)


@pytest.mark.asyncio
async def test_admin_order_list_and_detail_use_authoritative_credit(m2_session):
    order, _, _, _ = await pending_stock_order(m2_session)
    m2_session.add(
        Payment(
            order_id=order.id,
            reference="PAY-ADMIN-CREDIT",
            provider="mock",
            amount=Decimal("40.00"),
            currency="NGN",
            applied_amount=Decimal("40.00"),
            actual_received_amount=Decimal("40.00"),
            actual_received_currency="NGN",
            financial_version=1,
            checkout_email=order.customer_email,
            status="successful",
            paid_at=datetime.now(UTC),
            verified_at=datetime.now(UTC),
            provider_transaction_id="admin-credit",
        )
    )
    reader = User(
        full_name="Order reader",
        username="order-reader",
        email="order-reader@example.test",
        password_hash="unused",
        role=Role(name="order-reader", permissions=[Permission(code="orders.read")]),
        password_changed_at=datetime.now(UTC),
    )
    m2_session.add(reader)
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
        listing = await client.get("/api/v1/admin/orders")
        detail = await client.get(f"/api/v1/admin/orders/{order.id}")
    assert listing.status_code == 200, listing.text
    assert detail.status_code == 200, detail.text
    for row in (listing.json()["items"][0], detail.json()):
        assert row["paid_amount"] == "40.00"
        assert row["outstanding_balance"] == "60.00"
        assert row["currency"] == "NGN"
