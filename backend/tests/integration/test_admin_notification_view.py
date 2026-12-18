from datetime import UTC, datetime

import pytest
from httpx import ASGITransport, AsyncClient

from app.core.config import Settings
from app.db.session import get_db
from app.main import create_app
from app.modules.identity.dependencies import current_user
from app.modules.identity.models import Permission, Role, User
from app.modules.notifications.models import Notification
from tests.integration.test_refunds_rollovers_m7 import seed_order

pytest_plugins = ("tests.integration.m2_fixtures",)


@pytest.mark.asyncio
async def test_notification_list_uses_order_reference_and_keeps_recipient_masked(m2_session):
    _, customer, order = await seed_order(m2_session, purchase_type="in_stock")
    reader = User(
        full_name="Notification reader", username="notification-reader",
        email="notification-reader@example.test", password_hash="unused",
        role=Role(name="notification-reader", permissions=[Permission(code="notifications.read")]),
        password_changed_at=datetime.now(UTC),
    )
    m2_session.add(reader)
    await m2_session.flush()
    row = Notification(
        order_id=order.id, recipient_phone=order.customer_phone,
        event_type="order_received", template_name="order_received",
        template_language="en_US", payload={"parameters": []},
        idempotency_key="notification-view", attempt_count=1,
        provider_message_id="provider-message-one",
    )
    m2_session.add(row)
    await m2_session.flush()
    app = create_app(Settings(database_url="", test_database_url="", jwt_secret="x" * 32, _env_file=None))

    async def db_override():
        yield m2_session

    async def user_override():
        return reader

    app.dependency_overrides[get_db] = db_override
    app.dependency_overrides[current_user] = user_override
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://testserver") as client:
        listing = await client.get(f"/api/v1/admin/notifications?order_id={order.id}")
        by_customer = await client.get(f"/api/v1/admin/notifications?customer_id={customer.id}")
        detail = await client.get(f"/api/v1/admin/notifications/{row.id}")
    assert listing.status_code == 200, listing.text
    assert listing.json()["items"][0]["order_reference"] == order.reference
    assert listing.json()["items"][0]["recipient_phone"] == "***4567"
    assert by_customer.json()["total"] == 1
    assert "provider_message_id" not in listing.json()["items"][0]
    assert detail.json()["provider_message_id"] == "provider-message-one"
