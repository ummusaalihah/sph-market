from datetime import UTC, datetime, timedelta
from decimal import Decimal
from uuid import uuid4

import pytest
from httpx import ASGITransport, AsyncClient

from app.core.config import Settings
from app.db.session import get_db
from app.main import create_app
from app.modules.customers.models import Customer
from app.modules.identity.dependencies import current_user
from app.modules.identity.models import Permission, Role, User
from app.modules.orders.models import Order
from app.modules.payments.models import Payment
from app.modules.procurement.models import MoqCampaign, ProcurementBatch
from app.modules.refunds.models import Refund, RefundTransaction
from app.modules.reporting.service import financial_report, lagos_date_bounds
from app.modules.rollovers.models import OrderRollover

pytest_plugins = ("tests.integration.m2_fixtures",)


@pytest.mark.asyncio
async def test_worker_cannot_read_or_export_financial_report(m2_session):
    app = create_app(Settings(database_url="", test_database_url="", _env_file=None))
    worker = User(role=Role(name="worker", permissions=[Permission(code="reports.orders.read")]))
    async def db_override():
        yield m2_session
    app.dependency_overrides[get_db] = db_override
    app.dependency_overrides[current_user] = lambda: worker
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://testserver") as client:
        report = await client.get("/api/v1/admin/reports/financial")
        export = await client.get("/api/v1/admin/reports/financial/export.xlsx")
    assert report.status_code == 403
    assert export.status_code == 403


@pytest.mark.asyncio
async def test_financial_report_separates_receipts_credit_refunds_and_current_balances(m2_session):
    now = datetime.now(UTC)
    user = User(full_name="Owner", username="m8-report-owner", email="m8-report@example.test", password_hash="unused", role=Role(name="m8-report-owner"), password_changed_at=now)
    customer = Customer(full_name="Buyer", phone_number="+2348031234567", email="buyer@example.test")
    m2_session.add_all([user, customer])
    await m2_session.flush()

    def order(status: str, total: str) -> Order:
        return Order(reference=uuid4().hex.upper(), customer_id=customer.id, purchase_type="in_stock", source="web", status=status, fulfilment_method="pickup", currency="NGN", subtotal=Decimal(total), shipping_total=Decimal(0), total_amount=Decimal(total), required_deposit_percentage=Decimal(100), refund_percentage=Decimal(90), customer_name=customer.full_name, customer_phone=customer.phone_number, customer_email=customer.email, idempotency_key=uuid4().hex, idempotency_scope="web", request_fingerprint="a"*64, quote_expires_at=now+timedelta(minutes=10), created_by=user.id)

    active = order("confirmed", "100.00")
    cancelled = order("cancelled", "50.00")
    cancelled.cancellation_initiator = "business"
    m2_session.add_all([active, cancelled])
    await m2_session.flush()
    paid_active = Payment(order_id=active.id, reference="M8-ACTIVE", provider="mock", amount=Decimal("50.00"), currency="NGN", actual_received_amount=Decimal("60.00"), actual_received_currency="NGN", applied_amount=Decimal("50.00"), financial_version=1, checkout_email=active.customer_email, status="successful", paid_at=now, verified_at=now, applied_at=now, provider_transaction_id="m8-active")
    paid_cancelled = Payment(order_id=cancelled.id, reference="M8-CANCELLED", provider="mock", amount=Decimal("40.00"), currency="NGN", actual_received_amount=Decimal("40.00"), actual_received_currency="NGN", applied_amount=Decimal("40.00"), financial_version=1, checkout_email=cancelled.customer_email, status="successful", paid_at=now, verified_at=now, applied_at=now, provider_transaction_id="m8-cancelled")
    pending = Payment(order_id=active.id, reference="M8-PENDING", provider="mock", amount=Decimal("20.00"), currency="NGN", applied_amount=Decimal(0), financial_version=1, checkout_email=active.customer_email, status="pending")
    m2_session.add_all([paid_active, paid_cancelled, pending])
    await m2_session.flush()
    done = Refund(order_id=cancelled.id, reference="M8-REF-DONE", refund_type="cancellation", eligible_amount=Decimal("40.00"), refund_percentage=Decimal(100), refund_amount=Decimal("10.00"), policy_snapshot={}, status="successful", reason="Refunded", completed_at=now)
    owed = Refund(order_id=cancelled.id, reference="M8-REF-OWED", refund_type="cancellation", eligible_amount=Decimal("30.00"), refund_percentage=Decimal(100), refund_amount=Decimal("5.00"), policy_snapshot={}, status="pending", reason="Remaining obligation")
    m2_session.add_all([done, owed])
    await m2_session.flush()
    m2_session.add(RefundTransaction(refund_id=done.id, payment_id=paid_cancelled.id, reference="M8-REF-TXN", provider_refund_id="m8-refund", amount=Decimal("10.00"), status="successful", verified_at=now, processed_at=now))
    await m2_session.commit()
    start, end = lagos_date_bounds(now.date(), now.date())
    report = await financial_report(m2_session, start, end)
    assert report["period"]["verified_cash_received"]["NGN"] == "100.00"
    assert report["period"]["accepted_applied_payments"]["NGN"] == "90.00"
    assert report["period"]["completed_refunds"]["NGN"] == "10.00"
    assert report["current"]["active_refund_obligations"]["NGN"] == "5.00"
    assert report["current"]["unfulfilled_order_value"]["NGN"] == "100.00"
    assert report["current"]["collectible_balances"]["NGN"] == "50.00"

    batch = ProcurementBatch(reference="M8-BATCH", name="Replacement batch", shipping_method="sea", closes_at=now + timedelta(days=7), created_by=user.id)
    m2_session.add(batch)
    await m2_session.flush()
    campaign = MoqCampaign(batch_id=batch.id, name="Replacement campaign", min_quantity=1, created_by=user.id)
    replacement = order("confirmed", "40.00")
    m2_session.add_all([campaign, replacement])
    await m2_session.flush()
    m2_session.add(OrderRollover(source_order_id=cancelled.id, destination_order_id=replacement.id, destination_campaign_id=campaign.id, previous_total_amount=Decimal("50.00"), previous_terms_snapshot={}, offered_total_amount=Decimal("40.00"), offered_terms_snapshot={}, credit_amount=Decimal("30.00"), payment_allocations=[], proposal_fingerprint="b" * 64, status="completed", expires_at=now + timedelta(days=1), completed_at=now))
    await m2_session.commit()
    rollover_report = await financial_report(m2_session, start, end)
    assert rollover_report["period"]["verified_cash_received"]["NGN"] == "100.00"
    assert rollover_report["period"]["orders_created_value"]["NGN"] == "150.00"
    assert rollover_report["period"]["rollover_credit"]["NGN"] == "30.00"
    assert rollover_report["current"]["collectible_balances"]["NGN"] == "60.00"
