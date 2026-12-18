from datetime import UTC, datetime
from uuid import uuid4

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
async def test_payment_list_filters_by_order_for_contextual_navigation(m2_session):
    order, _, _, payment = await pending_stock_order(m2_session)
    reader = User(
        full_name="Payment reader",
        username="payment-reader",
        email="payment-reader@example.test",
        password_hash="unused",
        role=Role(
            name="payment-reader", permissions=[Permission(code="payments.read")]
        ),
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
        matching = await client.get(f"/api/v1/admin/payments?order_id={order.id}")
        missing = await client.get(f"/api/v1/admin/payments?order_id={uuid4()}")
    assert matching.status_code == 200, matching.text
    assert [item["id"] for item in matching.json()["items"]] == [str(payment.id)]
    assert matching.json()["items"][0]["applied_amount"] == "0.00"
    assert missing.status_code == 200
    assert missing.json()["items"] == []
