import asyncio
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from unittest.mock import AsyncMock, Mock

import pytest
from sqlalchemy import select, text

from app.core.config import Settings
from app.core.exceptions import ProviderUnavailableError
from app.modules.customers.models import Customer
from app.modules.identity.models import User
from app.modules.notifications.models import Notification
from app.modules.notifications.provider import MockNotificationProvider
from app.modules.orders import receipt
from app.modules.orders.models import OrderItem
from app.modules.payments.models import Payment
from app.modules.payments.provider import MockPaymentProvider, VerificationResult
from app.modules.procurement.models import ProcurementBatch
from app.worker import Worker, operations
from tests.integration.test_payments_m5 import pending_stock_order

pytest_plugins = ("tests.integration.m2_fixtures",)
pytestmark = pytest.mark.asyncio


async def test_failed_transaction_does_not_poison_next_job(db_session_factory):
    sessions = []

    async def fail(session):
        sessions.append(session)
        await session.execute(text("SELECT 1 / 0"))

    async def recover(session):
        sessions.append(session)
        return await session.scalar(text("SELECT 1"))

    runner = Worker(
        db_session_factory,
        Settings(_env_file=None),
        {"first": fail, "next": recover},
        "embedded",
    )
    assert await runner.run_worker_iteration() == 1
    assert sessions[0] is not sessions[1]
    assert not any(session.in_transaction() for session in sessions)
    assert runner.health.consecutive_failures == 1


async def test_restart_and_overlapping_modes_reconcile_once(
    m2_schema, db_session_factory, monkeypatch
):
    now = datetime.now(UTC)
    async with db_session_factory() as session:
        order, _, _, payment = await pending_stock_order(session)
        customer = await session.get(Customer, order.customer_id)
        customer.whatsapp_consent_at = now
        payment.reconcile_lease_until = now - timedelta(seconds=1)
        batch = ProcurementBatch(
            reference="expired",
            name="Expired",
            status="open",
            shipping_method="air",
            closes_at=now - timedelta(hours=1),
            created_by=await session.scalar(select(User.id)),
        )
        session.add(batch)
        await session.commit()
        reference = payment.reference
    config = Settings(
        _env_file=None,
        fx_provider="disabled",
        whatsapp_templates={"payment_confirmed": "payment_confirmed"},
        whatsapp_document_templates=[],
    )
    payment_provider = MockPaymentProvider()
    notification = MockNotificationProvider()

    def runner(mode):
        return Worker(
            db_session_factory,
            config,
            operations(config, payment_provider, notification),
            mode,
        )

    payment_provider.verify = AsyncMock(side_effect=ProviderUnavailableError())
    first = runner("embedded")
    assert await first.run_worker_iteration() == 1
    assert first.health.last_error == "ProviderUnavailableError"
    async with db_session_factory() as session:
        assert await session.scalar(select(ProcurementBatch.status)) == "closed"
        payment = await session.scalar(select(Payment))
        assert payment.status == "pending" and payment.next_reconcile_at > now
        payment.next_reconcile_at = now
        await session.commit()

    payment_provider.verify = AsyncMock(
        return_value=VerificationResult(reference, "success", 10000, "NGN", "synthetic")
    )
    render = Mock(return_value=b"%PDF-synthetic")
    monkeypatch.setattr(receipt, "render_receipt", render)
    peers = [runner("standalone"), runner("embedded")]
    counts = await asyncio.gather(*(peer.run_worker_iteration() for peer in peers))
    assert sum(counts) == 3
    assert all(peer.health.last_successful for peer in peers)
    assert await runner("embedded").run_worker_iteration() == 0
    payment_provider.verify.assert_awaited_once_with(reference)
    render.assert_called_once()
    assert len(notification.sent) == 1
    async with db_session_factory() as session:
        assert (await session.scalars(select(Notification.status))).one() == "sent"
        assert await session.scalar(select(OrderItem.reservation_status)) == "committed"
        assert await session.scalar(select(Payment.applied_amount)) == Decimal("100.00")
        assert await session.scalar(select(Payment.receipt_pdf)) == b"%PDF-synthetic"
        assert await session.scalar(select(ProcurementBatch.version)) == 2
