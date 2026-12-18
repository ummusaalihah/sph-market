from datetime import UTC, datetime
from decimal import Decimal

import pytest
from sqlalchemy import func, select

from app.core.exceptions import ConflictError
from app.modules.payments.models import Payment
from app.modules.refunds.models import Refund
from app.modules.refunds.service import preview_refund, refund_for_order
from tests.integration.test_refunds_rollovers_m7 import seed_order

pytest_plugins = ("tests.integration.m2_fixtures",)


@pytest.mark.asyncio
async def test_refund_preview_is_read_only_and_stale_amount_requires_fresh_confirmation(
    m2_session,
):
    user, _, order = await seed_order(
        m2_session, status="cancelled", purchase_type="in_stock"
    )
    order.cancellation_initiator = "customer"
    order_id, actor_id = order.id, user.id
    m2_session.add(
        Payment(
            order_id=order_id,
            reference="PAY-PREVIEW-1",
            provider="mock",
            amount=Decimal("40.00"),
            currency="NGN",
            actual_received_amount=Decimal("40.00"),
            actual_received_currency="NGN",
            applied_amount=Decimal("40.00"),
            financial_version=1,
            checkout_email=order.customer_email,
            status="successful",
            paid_at=datetime.now(UTC),
            verified_at=datetime.now(UTC),
            provider_transaction_id="preview-1",
        )
    )
    await m2_session.commit()

    preview = await preview_refund(m2_session, order_id, "cancellation")
    assert preview["eligible_amount"] == "40.00"
    assert preview["refund_amount"] == "36.00"
    assert preview["non_refundable_amount"] == "4.00"
    assert await m2_session.scalar(select(func.count()).select_from(Refund)) == 0
    await m2_session.rollback()

    m2_session.add(
        Payment(
            order_id=order_id,
            reference="PAY-PREVIEW-2",
            provider="mock",
            amount=Decimal("10.00"),
            currency="NGN",
            actual_received_amount=Decimal("10.00"),
            actual_received_currency="NGN",
            applied_amount=Decimal("10.00"),
            financial_version=1,
            checkout_email="buyer@example.test",
            status="successful",
            paid_at=datetime.now(UTC),
            verified_at=datetime.now(UTC),
            provider_transaction_id="preview-2",
        )
    )
    await m2_session.commit()

    with pytest.raises(ConflictError, match="preview again"):
        await refund_for_order(
            m2_session,
            order_id,
            "cancellation",
            "Customer request",
            actor_id,
            expected_fingerprint=preview["fingerprint"],
        )
    await m2_session.rollback()
    refreshed = await preview_refund(m2_session, order_id, "cancellation")
    assert refreshed["refund_amount"] == "45.00"
    assert refreshed["fingerprint"] != preview["fingerprint"]
    await m2_session.rollback()
    refund = await refund_for_order(
        m2_session,
        order_id,
        "cancellation",
        "Customer request",
        actor_id,
        expected_fingerprint=refreshed["fingerprint"],
    )
    assert refund.refund_amount == Decimal("45.00")
