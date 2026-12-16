from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest
from sqlalchemy import select

from app.core.exceptions import ResourceNotFoundError
from app.modules.identity.models import User
from app.modules.orders.service import track_order
from app.modules.payments.provider import VerificationResult
from app.modules.payments.service import apply_verified_result
from app.modules.procurement.models import ProcurementBatch
from tests.integration.test_payments_m5 import pending_stock_order

pytest_plugins = ("tests.integration.m2_fixtures",)


@pytest.mark.asyncio
async def test_tracking_uses_applied_credit_without_payment_reference(m2_session):
    order, item, _, payment = await pending_stock_order(m2_session)
    batch = ProcurementBatch(reference="TRACK-BATCH", name="Tracking batch", shipping_method="air", closes_at=datetime.now(UTC) + timedelta(days=2), created_by=await m2_session.scalar(select(User.id)))
    m2_session.add(batch)
    await m2_session.flush()
    order.purchase_type = "preorder"
    order.batch_id = batch.id
    order.required_deposit_percentage = Decimal(50)
    item.reservation_status = "not_required"
    payment.amount = Decimal("50.00")
    await m2_session.flush()
    await apply_verified_result(m2_session, payment.id, VerificationResult(reference=payment.reference, status="success", amount_kobo=5000, currency="NGN", transaction_id="tracking-deposit"))

    tracked = await track_order(m2_session, order.reference, order.customer_phone)
    assert tracked["paid_amount"] == "50.00"
    assert tracked["outstanding_balance"] == "50.00"
    assert tracked["rollover_available"] is False
    assert "customer_email" not in tracked

    with pytest.raises(ResourceNotFoundError):
        await track_order(m2_session, order.reference, "+2348039999999")
