from datetime import UTC, datetime

import pytest
from httpx import ASGITransport, AsyncClient

from app.core.config import Settings
from app.db.session import get_db
from app.main import create_app
from app.modules.identity.dependencies import current_user
from app.modules.identity.models import Permission, Role, User
from tests.integration.test_payments_m5 import pending_stock_order

pytest_plugins = ("tests.integration.m2_fixtures",)


@pytest.mark.asyncio
async def test_payment_search_uses_business_references_and_customer_name(m2_session):
    order, _, _, payment = await pending_stock_order(m2_session)
    reader = User(
        full_name="Payment reader",
        username="payment-search-reader",
        email="payment-search-reader@example.test",
        password_hash="unused",
        role=Role(
            name="payment-search-reader",
            permissions=[Permission(code="payments.read")],
        ),
        password_changed_at=datetime.now(UTC),
    )
    m2_session.add(reader)
    await m2_session.flush()
    app = create_app(
        Settings(database_url="", test_database_url="", jwt_secret="x" * 32, _env_file=None)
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
        by_order = await client.get(
            "/api/v1/admin/payments", params={"search": order.reference}
        )
        by_payment = await client.get(
            "/api/v1/admin/payments", params={"search": payment.reference}
        )
        by_customer = await client.get(
            "/api/v1/admin/payments", params={"search": order.customer_name}
        )
        missing = await client.get(
            "/api/v1/admin/payments", params={"search": "unmatched-reference"}
        )

    for response in (by_order, by_payment, by_customer):
        assert response.status_code == 200, response.text
        assert [item["id"] for item in response.json()["items"]] == [str(payment.id)]
        assert response.json()["items"][0]["order_reference"] == order.reference
        assert response.json()["items"][0]["customer_name"] == order.customer_name
    assert missing.status_code == 200
    assert missing.json()["items"] == []
