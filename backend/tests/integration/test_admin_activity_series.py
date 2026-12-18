from datetime import UTC, date, datetime
from decimal import Decimal

import pytest

from app.modules.payments.models import Payment
from app.modules.reporting.service import activity_series, lagos_date_bounds
from tests.integration.test_refunds_rollovers_m7 import seed_order

pytest_plugins = ("tests.integration.m2_fixtures",)


@pytest.mark.asyncio
async def test_activity_series_uses_lagos_calendar_days_and_recorded_payment_events(
    m2_session,
):
    _, _, order = await seed_order(m2_session, purchase_type="in_stock")
    event_time = datetime(2026, 12, 15, 23, 30, tzinfo=UTC)
    order.created_at = event_time
    m2_session.add(
        Payment(
            order_id=order.id,
            reference="PAY-SERIES",
            provider="mock",
            amount=Decimal("20.00"),
            currency="NGN",
            actual_received_amount=Decimal("20.00"),
            actual_received_currency="NGN",
            applied_amount=Decimal("20.00"),
            financial_version=1,
            checkout_email=order.customer_email,
            status="successful",
            paid_at=event_time,
            verified_at=event_time,
            applied_at=event_time,
            provider_transaction_id="series-1",
        )
    )
    await m2_session.flush()
    start, end = lagos_date_bounds(date(2026, 12, 15), date(2026, 12, 16))
    result = await activity_series(m2_session, start, end)
    assert result["days"] == [
        {
            "date": "2026-12-15",
            "orders_created": 0,
            "verified_receipts": 0,
            "accepted_payments": 0,
        },
        {
            "date": "2026-12-16",
            "orders_created": 1,
            "verified_receipts": 1,
            "accepted_payments": 1,
        },
    ]
