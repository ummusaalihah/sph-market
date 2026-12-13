import asyncio
import hashlib
import hmac
import json
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import func, select

from app.core.config import Settings
from app.core.exceptions import ConflictError
from app.db.session import get_db
from app.main import create_app
from app.modules.catalogue.models import Product, ProductVariant
from app.modules.customers.models import Customer
from app.modules.identity.models import Role, User
from app.modules.offers.models import PurchaseOffer
from app.modules.orders.models import Order, OrderItem
from app.modules.orders.service import release_expired_unpaid
from app.modules.payments.models import Payment, WebhookInbox
from app.modules.payments.permissions import provision_m5_permissions
from app.modules.payments.provider import MockPaymentProvider, VerificationResult
from app.modules.payments.service import apply_verified_result, initialize_payment
from app.modules.payments.worker import process_webhook_work, reconcile_pending_payment
from app.modules.procurement.models import ProcurementBatch

pytest_plugins = ("tests.integration.m2_fixtures",)


async def pending_stock_order(session):
    user = User(full_name="Owner", username="payment-owner", email="owner@example.test", password_hash="unused", role=Role(name="payment-owner"), password_changed_at=datetime.now(UTC))
    session.add(user)
    await session.flush()
    customer = Customer(full_name="Ada Obi", phone_number="+2348031234567", email="ada@example.test")
    product = Product(name="Clock", slug="payment-clock", is_active=True, created_by=user.id)
    variant = ProductVariant(product=product, sku="PAYMENT-CLOCK", name="Black", attributes={}, stock_quantity=0)
    session.add_all([customer, product, variant])
    await session.flush()
    offer = PurchaseOffer(variant_id=variant.id, purchase_type="in_stock", selling_price=Decimal("100.00"), is_active=True, created_by=user.id)
    session.add(offer)
    await session.flush()
    order = Order(reference="A" * 32, customer_id=customer.id, purchase_type="in_stock", source="web", status="pending", fulfilment_method="pickup", currency="NGN", subtotal=Decimal("100.00"), shipping_total=Decimal(0), total_amount=Decimal("100.00"), required_deposit_percentage=Decimal(100), refund_percentage=Decimal(90), customer_name=customer.full_name, customer_phone=customer.phone_number, customer_email=customer.email, idempotency_key="payment-order", idempotency_scope="web", request_fingerprint="a" * 64, quote_expires_at=datetime.now(UTC) + timedelta(minutes=15))
    session.add(order)
    await session.flush()
    item = OrderItem(order_id=order.id, variant_id=variant.id, offer_id=offer.id, product_name="Clock", variant_name="Black", variant_attributes={}, sku=variant.sku, quantity=1, unit_price=Decimal("100.00"), unit_shipping_fee=Decimal(0), reservation_status="reserved")
    payment = Payment(order_id=order.id, reference="PAY-M5-A", provider="mock", amount=Decimal("100.00"), currency="NGN", financial_version=1, checkout_email=customer.email, status="pending")
    session.add_all([item, payment])
    await session.flush()
    return order, item, variant, payment


@pytest.mark.asyncio
async def test_verified_full_stock_payment_commits_reservation_once(m2_session):
    order, item, variant, payment = await pending_stock_order(m2_session)
    proof = VerificationResult(reference=payment.reference, status="success", amount_kobo=10000, currency="NGN", transaction_id="provider-m5-1")
    await apply_verified_result(m2_session, payment.id, proof)
    await apply_verified_result(m2_session, payment.id, proof)
    assert order.status == "confirmed"
    assert payment.status == "successful"
    assert payment.applied_amount == Decimal("100.00")
    assert item.reservation_status == "committed"
    assert variant.stock_quantity == 0


@pytest.mark.asyncio
async def test_mismatched_payment_is_recorded_for_review_without_order_credit(m2_session):
    order, item, variant, payment = await pending_stock_order(m2_session)
    proof = VerificationResult(reference=payment.reference, status="success", amount_kobo=9000, currency="NGN", transaction_id="provider-m5-2")
    await apply_verified_result(m2_session, payment.id, proof)
    assert payment.status == "successful"
    assert payment.actual_received_amount == Decimal("90.00")
    assert payment.applied_amount == Decimal(0)
    assert payment.requires_review is True
    assert order.status == "pending"
    assert item.reservation_status == "reserved"
    assert variant.stock_quantity == 0


@pytest.mark.asyncio
async def test_payment_initialization_is_idempotent_and_preserves_pending_attempt(m2_session):
    order, item, variant, payment = await pending_stock_order(m2_session)
    await m2_session.delete(payment)
    await m2_session.flush()
    provider = MockPaymentProvider()
    first = await initialize_payment(m2_session, order.reference, order.customer_phone, Decimal("100.00"), "m5-init-key", provider)
    second = await initialize_payment(m2_session, order.reference, order.customer_phone, Decimal("100.00"), "m5-init-key", provider)
    assert first == second
    assert first["amount"] == "100.00"
    assert first["status"] == "pending"
    assert first["authorization_url"].startswith("mock://")
    assert item.reservation_status == "reserved"
    assert variant.stock_quantity == 0
    with pytest.raises(ConflictError):
        await initialize_payment(m2_session, order.reference, order.customer_phone, Decimal("99.00"), "m5-init-key", provider)


@pytest.mark.asyncio
async def test_signed_webhook_is_durable_deduplicated_and_verified_by_worker(m2_session):
    order, item, variant, payment = await pending_stock_order(m2_session)
    provider = MockPaymentProvider()
    provider.set_verification(payment.reference, VerificationResult(reference=payment.reference, status="success", amount_kobo=10000, currency="NGN", transaction_id="provider-webhook-1"))
    app = create_app(Settings(database_url="", test_database_url="", jwt_secret="x" * 32, paystack_webhook_secrets=["whsec_test"], _env_file=None))
    app.state.payment_provider = provider

    async def db_override():
        yield m2_session

    app.dependency_overrides[get_db] = db_override
    raw = json.dumps({"event": "charge.success", "data": {"reference": payment.reference}}, separators=(",", ":")).encode()
    timestamp = int(datetime.now(UTC).timestamp())
    signature = hmac.new(b"whsec_test", f"{timestamp}.".encode() + raw, hashlib.sha512).hexdigest()
    header = {"Paystack-Signature": f"t={timestamp},v1=whk_test:{signature}"}
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://testserver") as client:
        accepted = await client.post("/api/v1/webhooks/paystack", content=raw, headers=header)
        assert accepted.status_code == 200, accepted.text
        assert order.status == "pending"
        assert await m2_session.scalar(select(func.count()).select_from(WebhookInbox)) == 1
        assert await process_webhook_work(m2_session, provider) == 1
        assert order.status == "confirmed"
        assert item.reservation_status == "committed"
        assert variant.stock_quantity == 0
        assert (await client.post("/api/v1/webhooks/paystack", content=raw, headers=header)).status_code == 200
        assert await m2_session.scalar(select(func.count()).select_from(WebhookInbox)) == 1
        assert (await client.post("/api/v1/webhooks/paystack", content=raw, headers={"Paystack-Signature": "t=bad,v1=whk_bad:bad", "x-paystack-signature": "0" * 128})).status_code == 401


@pytest.mark.asyncio
async def test_guest_payment_api_initializes_and_verifies_mock_transaction(m2_session):
    order, item, variant, seeded = await pending_stock_order(m2_session)
    variant_id = variant.id
    await m2_session.delete(seeded)
    await m2_session.flush()
    provider = MockPaymentProvider()
    app = create_app(Settings(database_url="", test_database_url="", jwt_secret="x" * 32, _env_file=None))
    app.state.payment_provider = provider

    async def db_override():
        yield m2_session

    app.dependency_overrides[get_db] = db_override
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://testserver") as client:
        payload = {"order_reference": order.reference, "phone_number": order.customer_phone, "amount": "100.00", "idempotency_key": "guest-payment-1"}
        created = await client.post("/api/v1/payments/initialize", json=payload)
        assert created.status_code == 201, created.text
        assert created.json()["status"] == "pending"
        assert (await client.post("/api/v1/payments/initialize", json=payload)).json() == created.json()
        provider.set_verification(created.json()["payment_reference"], VerificationResult(reference=created.json()["payment_reference"], status="success", amount_kobo=10000, currency="NGN", transaction_id="mock-api-1"))
        verified = await client.post("/api/v1/payments/verify", json={"order_reference": order.reference, "phone_number": order.customer_phone, "payment_reference": created.json()["payment_reference"]})
        assert verified.status_code == 200, verified.text
        assert verified.json()["status"] == "confirmed"
        assert verified.json()["outstanding_balance"] == "0.00"
        assert item.reservation_status == "committed"
        assert (await m2_session.get(ProductVariant, variant_id)).stock_quantity == 0


@pytest.mark.asyncio
async def test_failed_attempt_is_verified_before_reservation_release(m2_session):
    order, item, variant, payment = await pending_stock_order(m2_session)
    order.quote_expires_at = datetime.now(UTC) - timedelta(seconds=1)
    await m2_session.flush()
    assert await release_expired_unpaid(m2_session) == 0
    provider = MockPaymentProvider()
    provider.set_verification(payment.reference, VerificationResult(reference=payment.reference, status="failed", amount_kobo=0, currency="NGN", transaction_id="failed-1"))
    assert await reconcile_pending_payment(m2_session, provider) == 1
    assert payment.status == "failed"
    assert await release_expired_unpaid(m2_session) == 1
    assert order.status == "expired"
    assert item.reservation_status == "released"
    assert variant.stock_quantity == 1


@pytest.mark.asyncio
async def test_late_success_stays_reviewable_without_confirming_order(m2_session):
    order, item, _variant, payment = await pending_stock_order(m2_session)
    order.quote_expires_at = datetime.now(UTC) - timedelta(minutes=1)
    await m2_session.flush()
    proof = VerificationResult(reference=payment.reference, status="success", amount_kobo=10000, currency="NGN", transaction_id="late-m5-1", paid_at=datetime.now(UTC))
    await apply_verified_result(m2_session, payment.id, proof)
    assert payment.status == "successful"
    assert payment.requires_review is True
    assert payment.reconciliation_reason == "late_payment"
    assert payment.applied_amount == Decimal(0)
    assert order.status == "pending"
    assert item.reservation_status == "reserved"
    assert await release_expired_unpaid(m2_session) == 0


@pytest.mark.asyncio
async def test_concurrent_verified_settlement_applies_credit_once(m2_schema, db_session_factory):
    async with db_session_factory() as setup:
        order, item, variant, payment = await pending_stock_order(setup)
        order_id, item_id, variant_id, payment_id = order.id, item.id, variant.id, payment.id
        await setup.commit()
    proof = VerificationResult(reference="PAY-M5-A", status="success", amount_kobo=10000, currency="NGN", transaction_id="concurrent-m5-1")

    async def settle():
        async with db_session_factory() as session:
            await apply_verified_result(session, payment_id, proof)

    await asyncio.gather(settle(), settle())
    async with db_session_factory() as session:
        assert (await session.get(Payment, payment_id)).applied_amount == Decimal("100.00")
        assert (await session.get(Order, order_id)).status == "confirmed"
        assert (await session.get(OrderItem, item_id)).reservation_status == "committed"
        assert (await session.get(ProductVariant, variant_id)).stock_quantity == 0


@pytest.mark.asyncio
async def test_preorder_deposit_and_installment_follow_outstanding_balance(m2_session):
    order, item, variant, seeded = await pending_stock_order(m2_session)
    batch = ProcurementBatch(reference="M5-BATCH", name="M5 batch", shipping_method="air", closes_at=datetime.now(UTC) + timedelta(days=2), created_by=(await m2_session.scalar(select(User.id))))
    m2_session.add(batch)
    await m2_session.flush()
    order.purchase_type = "preorder"
    order.batch_id = batch.id
    order.required_deposit_percentage = Decimal(50)
    item.reservation_status = "not_required"
    seeded.amount = Decimal("50.00")
    await m2_session.flush()
    await apply_verified_result(m2_session, seeded.id, VerificationResult(reference=seeded.reference, status="success", amount_kobo=5000, currency="NGN", transaction_id="preorder-deposit"))
    assert seeded.applied_amount == Decimal("50.00")
    assert order.status == "confirmed"
    assert variant.stock_quantity == 0
    second = Payment(order_id=order.id, reference="PAY-M5-INSTALLMENT", provider="mock", amount=Decimal("50.00"), currency="NGN", financial_version=order.financial_version, checkout_email=order.customer_email)
    m2_session.add(second)
    await m2_session.flush()
    await apply_verified_result(m2_session, second.id, VerificationResult(reference=second.reference, status="success", amount_kobo=5000, currency="NGN", transaction_id="preorder-final"))
    assert second.applied_amount == Decimal("50.00")
    assert await m2_session.scalar(select(func.sum(Payment.applied_amount)).where(Payment.order_id == order.id)) == Decimal("100.00")


@pytest.mark.asyncio
async def test_currency_mismatch_and_webhook_retry_preserve_unapplied_receipt(m2_session):
    order, item, variant, payment = await pending_stock_order(m2_session)
    provider = MockPaymentProvider()
    from app.modules.payments.models import WebhookInbox
    entry = WebhookInbox(event_key="b" * 64, event_type="charge.success", reference=payment.reference)
    m2_session.add(entry)
    await m2_session.flush()
    assert await process_webhook_work(m2_session, provider) == 1
    assert entry.status == "retry"
    assert payment.applied_amount == 0
    provider.set_verification(payment.reference, VerificationResult(reference=payment.reference, status="success", amount_kobo=10000, currency="USD", transaction_id="m5-currency-mismatch"))
    entry.next_attempt_at = datetime.now(UTC) - timedelta(seconds=1)
    await m2_session.commit()
    assert await process_webhook_work(m2_session, provider) == 1
    await m2_session.refresh(entry)
    await m2_session.refresh(payment)
    assert entry.status == "review"
    assert payment.actual_received_currency == "USD"
    assert payment.reconciliation_reason == "currency_mismatch"
    assert payment.applied_amount == 0
    assert order.status == "pending"
    assert item.reservation_status == "reserved"
    assert variant.stock_quantity == 0


@pytest.mark.asyncio
async def test_owner_reverification_can_apply_corrected_provider_evidence(m2_session):
    order, item, _variant, payment = await pending_stock_order(m2_session)
    await apply_verified_result(m2_session, payment.id, VerificationResult(reference=payment.reference, status="success", amount_kobo=10000, currency="USD", transaction_id="corrected-provider"))
    assert payment.requires_review and payment.applied_amount == 0
    await apply_verified_result(m2_session, payment.id, VerificationResult(reference=payment.reference, status="success", amount_kobo=10000, currency="NGN", transaction_id="corrected-provider"))
    assert payment.applied_amount == Decimal("100.00")
    assert not payment.requires_review
    assert order.status == "confirmed"
    assert item.reservation_status == "committed"


@pytest.mark.asyncio
async def test_guest_payment_rate_limits_are_independent(m2_session):
    app = create_app(Settings(database_url="", test_database_url="", jwt_secret="x" * 32, payment_initialize_rate_limit_per_15_minutes=1, payment_verify_rate_limit_per_15_minutes=1, _env_file=None))
    async def db_override():
        yield m2_session
    app.dependency_overrides[get_db] = db_override
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://testserver") as client:
        payload = {"order_reference": "A" * 32, "phone_number": "+2348031234567", "amount": "100.00", "idempotency_key": "m5-limit-1"}
        first = await client.post("/api/v1/payments/initialize", json=payload)
        assert first.status_code == 404
        second = await client.post("/api/v1/payments/initialize", json=payload)
        assert second.status_code == 429 and int(second.headers["Retry-After"]) > 0
        verify = {"order_reference": "A" * 32, "phone_number": "+2348031234567", "payment_reference": "PAY-M5-UNKNOWN"}
        assert (await client.post("/api/v1/payments/verify", json=verify)).status_code == 404
        blocked = await client.post("/api/v1/payments/verify", json=verify)
        assert blocked.status_code == 429 and int(blocked.headers["Retry-After"]) > 0


@pytest.mark.asyncio
async def test_published_offer_checkout_and_verified_mock_payment_end_to_end(m2_session):
    seeded_order, seeded_item, variant, seeded_payment = await pending_stock_order(m2_session)
    offer_id = seeded_item.offer_id
    variant_id = variant.id
    await m2_session.delete(seeded_payment)
    await m2_session.delete(seeded_item)
    await m2_session.flush()
    await m2_session.delete(seeded_order)
    variant.stock_quantity = 1
    await m2_session.flush()
    provider = MockPaymentProvider()
    app = create_app(Settings(database_url="", test_database_url="", jwt_secret="x" * 32, _env_file=None))
    app.state.payment_provider = provider

    async def db_override():
        yield m2_session

    app.dependency_overrides[get_db] = db_override
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://testserver") as client:
        quote = await client.post("/api/v1/checkout/quote", json={"items": [{"offer_id": str(offer_id), "quantity": 1}], "fulfilment_method": "pickup"})
        assert quote.status_code == 200, quote.text
        created = await client.post("/api/v1/checkout/orders", json={"quote_token": quote.json()["quote_token"], "selected_groups": [quote.json()["groups"][0]["key"]], "customer": {"full_name": "Ada Obi", "phone_number": "+2348031234567", "email": "ada@example.test"}, "idempotency_key": "m5-e2e-checkout"})
        assert created.status_code == 201, created.text
        reference = created.json()["orders"][0]["reference"]
        assert await m2_session.scalar(select(ProductVariant.stock_quantity).where(ProductVariant.id == variant_id)) == 0
        initialized = await client.post("/api/v1/payments/initialize", json={"order_reference": reference, "phone_number": "+2348031234567", "amount": "100.00", "idempotency_key": "m5-e2e-payment"})
        assert initialized.status_code == 201, initialized.text
        payment_reference = initialized.json()["payment_reference"]
        provider.set_verification(payment_reference, VerificationResult(reference=payment_reference, status="success", amount_kobo=10000, currency="NGN", transaction_id="m5-e2e-provider"))
        verified = await client.post("/api/v1/payments/verify", json={"order_reference": reference, "phone_number": "+2348031234567", "payment_reference": payment_reference})
        assert verified.status_code == 200, verified.text
        assert verified.json()["status"] == "confirmed"
        assert verified.json()["outstanding_balance"] == "0.00"
    order = await m2_session.scalar(select(Order).where(Order.reference == reference))
    item = await m2_session.scalar(select(OrderItem).where(OrderItem.order_id == order.id))
    assert item.reservation_status == "committed"
    assert await m2_session.scalar(select(ProductVariant.stock_quantity).where(ProductVariant.id == variant_id)) == 0


@pytest.mark.asyncio
async def test_m5_permission_provisioning_is_repeatable_and_owner_only(m2_schema, db_session_factory):
    async with db_session_factory() as session:
        session.add_all([Role(name="owner"), Role(name="worker")])
        await session.commit()
    for _ in range(2):
        async with db_session_factory() as session:
            await provision_m5_permissions(session)
    async with db_session_factory() as session:
        from app.modules.identity.models import Permission
        grants = (await session.execute(select(Role.name, Permission.code).join(Role.permissions).where(Permission.code.like("payments.%")))).all()
    assert set(grants) == {("owner", "payments.read"), ("owner", "payments.verify"), ("owner", "payments.reconcile"), ("worker", "payments.read"), ("worker", "payments.verify")}
