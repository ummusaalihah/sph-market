from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest

from app.core.exceptions import ConflictError
from app.modules.catalogue.models import Product, ProductVariant
from app.modules.offers.models import PurchaseOffer
from app.modules.payments.models import Payment
from app.modules.procurement.models import MoqCampaign, ProcurementBatch
from app.modules.rollovers.service import (
    guest_rollover,
    lookup_rollover,
    propose_rollover,
)
from tests.integration.test_refunds_rollovers_m7 import seed_order

pytest_plugins = ("tests.integration.m2_fixtures",)


@pytest.mark.asyncio
async def test_rollover_acceptance_rejects_changed_credit_and_pricing_revision(m2_session):
    now = datetime.now(UTC)
    user, customer, source = await seed_order(m2_session, status="awaiting_moq_resolution", purchase_type="in_stock")
    old_batch = ProcurementBatch(reference="SNAP-OLD", name="Old", shipping_method="air", status="closed", closes_at=now - timedelta(days=1), created_by=user.id)
    old_campaign = MoqCampaign(batch=old_batch, name="Old MOQ", min_quantity=2, status="unsuccessful", created_by=user.id)
    new_batch = ProcurementBatch(reference="SNAP-NEW", name="New", shipping_method="sea", status="open", closes_at=now + timedelta(days=2), created_by=user.id)
    new_campaign = MoqCampaign(batch=new_batch, name="New MOQ", min_quantity=1, status="open", created_by=user.id)
    product = Product(name="Clock", slug="snapshot-clock", is_active=True, created_by=user.id)
    variant = ProductVariant(product=product, sku="SNAP-CLOCK", name="Standard", attributes={}, stock_quantity=0)
    m2_session.add_all([old_batch, old_campaign, new_batch, new_campaign, product, variant])
    await m2_session.flush()
    source.purchase_type = "moq"
    source.batch_id = old_batch.id
    source.moq_campaign_id = old_campaign.id
    offer = PurchaseOffer(variant_id=variant.id, batch_id=new_batch.id, moq_campaign_id=new_campaign.id, purchase_type="moq", selling_price=Decimal("60.00"), is_active=True, created_by=user.id)
    payment = Payment(order_id=source.id, reference="PAY-SNAPSHOT", provider="mock", amount=Decimal("40.00"), currency="NGN", actual_received_amount=Decimal("40.00"), actual_received_currency="NGN", applied_amount=Decimal("40.00"), financial_version=1, checkout_email=source.customer_email, status="successful", paid_at=now, verified_at=now)
    m2_session.add_all([offer, payment])
    await m2_session.commit()

    rollover = await propose_rollover(m2_session, source.id, new_campaign.id, [{"offer_id": str(offer.id), "quantity": 1}], now + timedelta(hours=1), user.id)
    snapshot = rollover.offered_terms_snapshot["financial_snapshot"]
    assert snapshot["original_order_value"] == "100.00"
    assert snapshot["proposed_order_value"] == "60.00"
    assert snapshot["eligible_transferred_payment"] == "40.00"
    assert snapshot["outstanding_balance"] == "20.00"
    assert snapshot["excess_refundable_amount"] == "0.00"
    assert snapshot["currency"] == "NGN"
    assert snapshot["pricing_revision"]
    assert snapshot["expires_at"]
    rollover_id, signature, source_reference, customer_phone, offer_id = (
        rollover.id, rollover.proposal_fingerprint, source.reference,
        customer.phone_number, offer.id,
    )

    m2_session.add(Payment(order_id=source.id, reference="PAY-SNAPSHOT-SECOND", provider="mock", amount=Decimal("10.00"), currency="NGN", actual_received_amount=Decimal("10.00"), actual_received_currency="NGN", applied_amount=Decimal("10.00"), financial_version=1, checkout_email=source.customer_email, status="successful", paid_at=now, verified_at=now))
    await m2_session.flush()
    with pytest.raises(ConflictError, match="financial terms changed"):
        await lookup_rollover(m2_session, source_reference, customer_phone)
    with pytest.raises(ConflictError, match="financial terms changed"):
        await guest_rollover(m2_session, rollover_id, source_reference, customer_phone, "accepted", signature)
    await m2_session.rollback()

    offer = await m2_session.get(PurchaseOffer, offer_id)
    offer.price_updated_at = now + timedelta(seconds=1)
    await m2_session.flush()
    with pytest.raises(ConflictError, match="financial terms changed"):
        await guest_rollover(m2_session, rollover_id, source_reference, customer_phone, "accepted", signature)
