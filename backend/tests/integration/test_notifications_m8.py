import asyncio
import hashlib
import hmac
import json
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from uuid import uuid4

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import func, select

from app.core.config import Settings
from app.db.session import get_db
from app.main import create_app
from app.modules.customers.models import Customer
from app.modules.identity.models import Role, User
from app.modules.notifications.models import Notification
from app.modules.notifications.provider import (
    MockNotificationProvider,
    PermanentNotificationError,
    UncertainNotificationError,
)
from app.modules.notifications.service import queue_event
from app.modules.notifications.worker import process_notification_work
from app.modules.orders.models import Order

pytest_plugins = ("tests.integration.m2_fixtures",)


@pytest.mark.asyncio
async def test_notification_is_deduplicated_and_delivered_only_with_consent(m2_session):
    now = datetime.now(UTC)
    user = User(full_name="Owner", username="m8-owner", email="m8-owner@example.test", password_hash="unused", role=Role(name="m8-owner"), password_changed_at=now)
    customer = Customer(full_name="Buyer", phone_number="+2348031234567", email="buyer@example.test")
    m2_session.add_all([user, customer])
    await m2_session.flush()
    order = Order(reference=uuid4().hex.upper(), customer_id=customer.id, purchase_type="in_stock", source="web", status="confirmed", fulfilment_method="pickup", currency="NGN", subtotal=Decimal("100.00"), shipping_total=Decimal(0), total_amount=Decimal("100.00"), required_deposit_percentage=Decimal(100), refund_percentage=Decimal(90), customer_name=customer.full_name, customer_phone=customer.phone_number, customer_email=customer.email, idempotency_key=uuid4().hex, idempotency_scope="web", request_fingerprint="a"*64, quote_expires_at=now+timedelta(minutes=10), created_by=user.id)
    m2_session.add(order)
    await m2_session.flush()
    first = await queue_event(m2_session, order, "order_received", str(order.id), template_name="order_received", template_language="en_US")
    second = await queue_event(m2_session, order, "order_received", str(order.id), template_name="order_received", template_language="en_US")
    assert first.id == second.id
    await m2_session.commit()
    provider = MockNotificationProvider()
    assert await process_notification_work(m2_session, provider) == 1
    record = await m2_session.get(Notification, first.id)
    assert record.requires_review is True
    assert record.provider_message_id is None
    assert len(provider.sent) == 0
    assert await m2_session.scalar(select(func.count()).select_from(Notification)) == 1
    customer.whatsapp_consent_at = datetime.now(UTC)
    await m2_session.commit()
    next_record = await queue_event(m2_session, order, "payment_confirmed", "payment-1", template_name="payment_confirmed", template_language="en_US")
    await m2_session.commit()
    assert await process_notification_work(m2_session, provider, {"payment_confirmed": "payment_confirmed"}) == 1
    delivered = await m2_session.get(Notification, next_record.id)
    assert delivered.status == "sent"
    assert delivered.provider_message_id == "mock-1"
    assert len(provider.sent) == 1
    app = create_app(Settings(database_url="", test_database_url="", whatsapp_app_secret="test-secret", _env_file=None))
    async def db_override():
        yield m2_session
    app.dependency_overrides[get_db] = db_override
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://testserver") as client:
        for state in ("read", "sent"):
            body = json.dumps({"object": "whatsapp_business_account", "entry": [{"changes": [{"value": {"statuses": [{"id": "mock-1", "status": state, "timestamp": str(int(now.timestamp()))}]}}]}]}).encode()
            signature = "sha256=" + hmac.new(b"test-secret", body, hashlib.sha256).hexdigest()
            response = await client.post("/api/v1/webhooks/whatsapp", content=body, headers={"x-hub-signature-256": signature})
            assert response.status_code == 200
    final = await m2_session.get(Notification, next_record.id)
    assert final.status == "read"
    assert final.read_at is not None

    uncertain = await queue_event(m2_session, order, "order_ready", "ready-1")
    await m2_session.commit()

    class UncertainProvider(MockNotificationProvider):
        async def send(self, recipient, template, language, parameters):
            raise UncertainNotificationError("provider_outcome_unknown")

    assert await process_notification_work(m2_session, UncertainProvider(), {"order_ready": "order_ready"}) == 1
    held = await m2_session.get(Notification, uncertain.id)
    assert held.status == "failed"
    assert held.requires_review is True
    assert held.attempt_count == 1
    assert await process_notification_work(m2_session, provider, {"order_ready": "order_ready"}) == 0
    await m2_session.refresh(order)

    permanent = await queue_event(m2_session, order, "order_cancelled", "cancelled-1")
    await m2_session.commit()

    class PermanentProvider(MockNotificationProvider):
        async def send(self, recipient, template, language, parameters):
            raise PermanentNotificationError("provider_rejected_message")

    assert await process_notification_work(m2_session, PermanentProvider(), {"order_cancelled": "order_cancelled"}) == 1
    rejected = await m2_session.get(Notification, permanent.id)
    assert rejected.status == "failed"
    assert rejected.requires_review is True


@pytest.mark.asyncio
async def test_concurrent_workers_claim_one_notification_once(m2_schema, db_session_factory):
    now = datetime.now(UTC)
    async with db_session_factory() as session:
        user = User(full_name="Owner", username="m8-concurrent-owner", email="m8-concurrent@example.test", password_hash="unused", role=Role(name="m8-concurrent-owner"), password_changed_at=now)
        customer = Customer(full_name="Buyer", phone_number="+2348031234567", email="buyer@example.test", whatsapp_consent_at=now)
        session.add_all([user, customer])
        await session.flush()
        order = Order(reference=uuid4().hex.upper(), customer_id=customer.id, purchase_type="in_stock", source="web", status="confirmed", fulfilment_method="pickup", currency="NGN", subtotal=Decimal("100.00"), shipping_total=Decimal(0), total_amount=Decimal("100.00"), required_deposit_percentage=Decimal(100), refund_percentage=Decimal(90), customer_name=customer.full_name, customer_phone=customer.phone_number, customer_email=customer.email, idempotency_key=uuid4().hex, idempotency_scope="web", request_fingerprint="a" * 64, quote_expires_at=now + timedelta(minutes=10), created_by=user.id)
        session.add(order)
        await session.flush()
        record = await queue_event(session, order, "order_received", str(order.id))
        identifier = record.id
        await session.commit()

    provider = MockNotificationProvider()

    async def run_worker():
        async with db_session_factory() as session:
            return await process_notification_work(session, provider, {"order_received": "order_received"})

    outcomes = await asyncio.gather(run_worker(), run_worker())
    assert sorted(outcomes) == [0, 1]
    assert len(provider.sent) == 1
    async with db_session_factory() as session:
        delivered = await session.get(Notification, identifier)
        assert delivered.status == "sent"
        assert delivered.attempt_count == 1
