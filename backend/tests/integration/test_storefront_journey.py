import json
from decimal import Decimal

import pytest
from httpx import AsyncClient, MockTransport, Response
from sqlalchemy import select

from app.modules.payments.models import Payment
from app.modules.payments.provider import PaystackPaymentProvider
from app.modules.payments.service import apply_verified_result, initialize_payment
from tests.integration.test_payments_m5 import pending_stock_order

pytest_plugins = ("tests.integration.m2_fixtures",)
pytestmark = pytest.mark.asyncio


async def test_tote_unexplained_charge_is_held(m2_session):
    order, item, _, attempt = await pending_stock_order(m2_session)
    order.subtotal = order.total_amount = item.unit_price = Decimal("4200.00")
    item.product_name, item.variant_name = "Everyday Tote", "Olive"
    await m2_session.delete(attempt)
    await m2_session.flush()

    def simulate(request):
        if request.method == "POST":
            body = json.loads(request.content)
            assert body == {
                "email": order.customer_email,
                "amount": 420000,
                "currency": "NGN",
                "reference": body["reference"],
            }
            data = {
                "reference": body["reference"],
                "authorization_url": "https://checkout.paystack.com/test",
            }
        else:
            data = {
                "reference": request.url.path.split("/")[-1],
                "status": "success",
                "amount": 436549,
                "currency": "NGN",
                "id": 123,
            }
        return Response(200, json={"status": True, "data": data})

    async with AsyncClient(
        base_url="https://api.paystack.co", transport=MockTransport(simulate)
    ) as client:
        provider = PaystackPaymentProvider("fixture", client)
        result = await initialize_payment(
            m2_session,
            order.reference,
            order.customer_phone,
            order.total_amount,
            "sf-038-retry",
            provider,
        )
        ref = result["payment_reference"]
        payment = await m2_session.scalar(
            select(Payment).where(Payment.reference == ref)
        )
        await apply_verified_result(m2_session, payment.id, await provider.verify(ref))
        assert payment.actual_received_amount == Decimal("4365.49")
        assert payment.requires_review and payment.applied_amount == 0
        assert order.status == "pending" and item.reservation_status == "reserved"


async def test_guest_checkout_device_privacy_return_and_receipt(m2_session):
    from httpx import ASGITransport

    from app.core.config import Settings
    from app.db.session import get_db
    from app.main import create_app
    from app.modules.notifications.models import Notification

    order, item, variant, _ = await pending_stock_order(m2_session)
    variant.stock_quantity = 2
    phone = order.customer_phone
    await m2_session.commit()
    origin = "http://testserver"
    app = create_app(
        Settings(
            _env_file=None,
            jwt_secret="x" * 40,
            trusted_origins=[origin],
            payment_provider="mock",
        )
    )

    async def override():
        yield m2_session

    app.dependency_overrides[get_db] = override
    transport = ASGITransport(app=app, client=("127.0.0.1", 1234))
    headers = {"origin": origin, "X-SPH-Guest": "1"}
    async with AsyncClient(transport=transport, base_url=origin, headers=headers) as c:
        root = "/api/v1/guest/"
        assert (
            await c.post(
                root + "session", headers={"origin": "https://untrusted.invalid"}
            )
        ).status_code == 403
        session = await c.post(root + "session")
        assert "HttpOnly" in session.headers["set-cookie"]
        cookie = c.cookies["sph_guest"]
        quote = await c.post(
            "/api/v1/checkout/quote",
            json={
                "items": [{"offer_id": str(item.offer_id), "quantity": 1}],
                "fulfilment_method": "pickup",
            },
        )
        assert quote.status_code == 200, quote.text
        payload = {
            "customer": {
                "phone_number": phone,
                "full_name": "Different buyer",
                "email": "buyer@example.test",
            },
            "quote_token": quote.json()["quote_token"],
            "selected_groups": ["in_stock"],
            "idempotency_key": "sf-checkout-test",
        }
        created = await c.post(root + "checkout", json=payload)
        assert created.status_code == 201, created.text
        assert (await c.post(root + "checkout", json=payload)).json() == created.json()
        assert (
            await c.post(root + "recover", json={"key": payload["idempotency_key"]})
        ).json()["created"]
        proof = {"order_reference": created.json()["orders"][0]["reference"]}
        history = await c.post(root + "orders", json={})
        assert history.json()["total"] == 1 and phone not in history.text
        body = {**proof, "amount": "100.00", "idempotency_key": "sf-pay-test"}
        payment = await c.post(root + "pay", json=body)
        assert payment.status_code == 201, payment.text
        ref = {"payment_reference": payment.json()["payment_reference"]}
        assert (await c.post(root + "receipt", json=ref)).status_code == 404
        assert (
            await c.post(root + "mock", json={**ref, "outcome": "successful"})
        ).status_code == 200
        for _ in range(2):
            checked = await c.post(root + "verify", json=ref)
            assert checked.status_code == 200, checked.text
            assert checked.json()["attempts"][0]["balance_at_issue"] == "0.00"
            assert checked.json()["cash"] == "100.00"
        pdf = await c.post(root + "receipt", json=ref)
        assert (
            pdf.content.startswith(b"%PDF")
            and "no-store" in pdf.headers["cache-control"]
        )
        assert len(list(await m2_session.scalars(select(Notification)))) == 2
        async with AsyncClient(
            transport=transport, base_url=origin, headers=headers
        ) as stranger:
            await stranger.post(root + "session")
            for action in ["receipt", "verify"]:
                assert (await stranger.post(root + action, json=ref)).status_code == 404
            assert (await stranger.post(root + "orders", json={})).json()["total"] == 0
            assert (
                await stranger.post(
                    root + "receipt", json={**ref, **proof, "phone_number": phone}
                )
            ).status_code == 200
            assert (await stranger.post(root + "orders", json={})).json()["total"] == 0
        await c.post(root + "forget")
        c.cookies.set("sph_guest", cookie)
        assert (await c.post(root + "receipt", json=ref)).status_code == 404


async def test_installment_receipts_and_approved_mock_amounts(m2_session):
    from datetime import UTC, datetime, timedelta

    from app.modules.customers.models import Customer
    from app.modules.identity.models import User
    from app.modules.notifications.provider import MockNotificationProvider
    from app.modules.notifications.worker import process_notification_work
    from app.modules.orders.guest import summary
    from app.modules.payments.provider import MockPaymentProvider, VerificationResult
    from app.modules.procurement.models import ProcurementBatch

    order, item, _, first = await pending_stock_order(m2_session)
    customer = await m2_session.get(Customer, order.customer_id)
    customer.whatsapp_consent_at = datetime.now(UTC)
    order.messaging_allowed = True
    batch = ProcurementBatch(
        reference="SF-AIR",
        name="SF Air",
        shipping_method="air",
        status="open",
        closes_at=datetime.now(UTC) + timedelta(days=2),
        created_by=await m2_session.scalar(select(User.id)),
    )
    m2_session.add(batch)
    await m2_session.flush()
    order.purchase_type = "preorder"
    order.batch_id = batch.id
    order.required_deposit_percentage = Decimal(50)
    item.reservation_status = "not_required"
    first.amount = Decimal(50)
    await m2_session.flush()
    provider = MockPaymentProvider()
    sender = MockNotificationProvider()
    for n, event in enumerate(["payment_confirmed", "balance_payment_confirmed"]):
        p = first
        if n:
            result = await initialize_payment(
                m2_session,
                order.reference,
                order.customer_phone,
                Decimal(50),
                "sf-second",
                provider,
            )
            p = await m2_session.scalar(
                select(Payment).where(Payment.reference == result["payment_reference"])
            )
        proof = VerificationResult(
            p.reference,
            "success",
            5000,
            "NGN",
            f"sf-{n}",
            paid_at=datetime.now(UTC),
            fee_kobo=55,
        )
        for _ in range(2):
            await apply_verified_result(
                m2_session, p.id, proof, provider_name=provider.name
            )
        assert p.provider_fee == Decimal("0.55") and p.applied_amount == Decimal(50)
        assert (
            await process_notification_work(
                m2_session, sender, {event: event}, amount_templates=[event]
            )
            == 1
        )
        assert sender.sent[-1][-1] == [
            order.reference,
            "50.00",
            "0.00" if n else "50.00",
        ]
        assert await process_notification_work(m2_session, sender) == 0
        await m2_session.refresh(order)
    data = await summary(m2_session, order)
    assert {a["balance_at_issue"] for a in data["attempts"]} == {"50.00", "0.00"}
    assert len({a["receipt"] for a in data["attempts"]}) == 2
    assert data["cash"] == "100.00" and data["collectible"] == "0.00"


@pytest.mark.parametrize(
    ("provider", "ref", "reason"),
    [
        ("paystack", "PAY-M5-A", "provider_mismatch"),
        ("mock", "PAY-OTHER", "reference_mismatch"),
    ],
)
async def test_reject_wrong_attempt_before_any_status_change(
    m2_session, provider, ref, reason
):
    from app.modules.payments.provider import VerificationResult

    order, item, _, payment = await pending_stock_order(m2_session)
    await apply_verified_result(
        m2_session,
        payment.id,
        VerificationResult(ref, "failed", None, None, None),
        provider_name=provider,
    )
    assert payment.requires_review and payment.reconciliation_reason == reason
    assert payment.status == "pending" and item.reservation_status == "reserved"
    assert order.status == "pending"


async def test_selective_checkout_price_scope_and_deadlines(m2_session):
    from datetime import UTC, datetime, timedelta

    from app.core.exceptions import ConflictError
    from app.modules.catalogue.router import public_product, public_products
    from app.modules.offers.models import PurchaseOffer
    from app.modules.orders.schemas import OrderRequest, QuoteRequest
    from app.modules.orders.service import create_orders, make_quote
    from app.modules.procurement.models import MoqCampaign, ProcurementBatch

    _, item, variant, _ = await pending_stock_order(m2_session)
    stock = await m2_session.get(PurchaseOffer, item.offer_id)
    variant.stock_quantity = 15
    stock.selling_price = Decimal(10000)
    offers = [stock]
    for method in ["air", "sea"]:
        batch = ProcurementBatch(
            reference="SF-" + method,
            name=method,
            shipping_method=method,
            status="open",
            closes_at=datetime.now(UTC) + timedelta(hours=1),
            created_by=stock.created_by,
        )
        m2_session.add(batch)
        await m2_session.flush()
        offers.append(
            PurchaseOffer(
                variant_id=variant.id,
                purchase_type="preorder",
                batch_id=batch.id,
                selling_price=Decimal(10000),
                shipping_fee=Decimal(1000),
                is_active=True,
                created_by=stock.created_by,
            )
        )
    campaign = MoqCampaign(
        batch_id=batch.id,
        name="Individual",
        min_quantity=10,
        qualification_mode="single_buyer",
        status="open",
        created_by=stock.created_by,
    )
    m2_session.add(campaign)
    await m2_session.flush()
    offers.append(
        PurchaseOffer(
            variant_id=variant.id,
            purchase_type="moq",
            batch_id=batch.id,
            moq_campaign_id=campaign.id,
            selling_price=Decimal(15000),
            is_active=True,
            created_by=stock.created_by,
        )
    )
    m2_session.add_all(offers)
    await m2_session.flush()
    found = await public_products(
        search=None,
        category=None,
        session=m2_session,
        limit=10,
        offset=0,
        min_price=Decimal(14000),
        max_price=None,
        qualification_mode="single_buyer",
    )
    assert found["total"] == 1
    details = await public_product("payment-clock", m2_session)
    assert next(
        o["progress"] for o in details["offers"] if o["purchase_type"] == "moq"
    ) == {"threshold_met": False}
    secret = "t" * 40
    request = QuoteRequest(
        items=[{"offer_id": o.id, "quantity": 1} for o in offers],
        fulfilment_method="pickup",
    )
    quote = await make_quote(m2_session, request, secret)
    groups = quote["groups"]
    assert len(groups) == 4
    assert sorted(g["total_amount"] for g in groups) == [
        "10000.00",
        "11000.00",
        "11000.00",
        "15000.00",
    ]
    customer = {
        "full_name": "Test User",
        "phone_number": "08012345678",
        "email": "buyer@example.test",
    }
    payload = OrderRequest(
        quote_token=quote["quote_token"],
        selected_groups=[
            "in_stock",
            next(g["key"] for g in groups if g["shipping_method"] == "air"),
        ],
        customer=customer,
        idempotency_key="select-two",
    )
    batch.closes_at = datetime.now(UTC) - timedelta(seconds=1)
    await m2_session.flush()
    result = await create_orders(m2_session, payload, secret)
    assert len(result["orders"]) == 2
    assert len((await public_product("payment-clock", m2_session))["offers"]) == 2
    with pytest.raises(ConflictError):
        await make_quote(m2_session, request, secret)


@pytest.mark.parametrize(
    ("mode", "quantities", "met"),
    [
        ("pooled", [3, 4, 3], True),
        ("single_buyer", [3, 4, 3], False),
        ("single_buyer", [3, 10, 3], True),
    ],
)
async def test_campaign_progress_privacy_and_resolution(
    m2_session, mode, quantities, met
):
    from datetime import UTC, datetime, timedelta

    from app.modules.catalogue.router import public_product
    from app.modules.offers.models import PurchaseOffer
    from app.modules.orders.models import Order
    from app.modules.orders.schemas import OrderRequest, QuoteRequest
    from app.modules.orders.service import create_orders, make_quote
    from app.modules.payments.provider import MockPaymentProvider, VerificationResult
    from app.modules.procurement.models import MoqCampaign, ProcurementBatch
    from app.modules.procurement.service import close_batch

    _, item, variant, _ = await pending_stock_order(m2_session)
    stock = await m2_session.get(PurchaseOffer, item.offer_id)
    now = datetime.now(UTC)
    batch = ProcurementBatch(
        reference="SF-GOAL",
        name="Group",
        shipping_method="air",
        status="open",
        closes_at=now + timedelta(hours=1),
        created_by=stock.created_by,
    )
    campaign = MoqCampaign(
        batch=batch,
        name="Goal",
        min_quantity=10,
        qualification_mode=mode,
        status="open",
        created_by=stock.created_by,
    )
    m2_session.add_all([batch, campaign])
    await m2_session.flush()
    offer = PurchaseOffer(
        variant_id=variant.id,
        purchase_type="moq",
        batch_id=batch.id,
        moq_campaign_id=campaign.id,
        selling_price=Decimal(100),
        is_active=True,
        created_by=stock.created_by,
    )
    m2_session.add(offer)
    await m2_session.flush()
    secret = "s" * 40
    for n, quantity in enumerate(quantities):
        request = QuoteRequest(
            items=[{"offer_id": offer.id, "quantity": quantity}],
            fulfilment_method="pickup",
        )
        quote = await make_quote(m2_session, request, secret)
        customer = {
            "full_name": "Group Buyer",
            "phone_number": f"0801234567{n}",
            "email": "buyer@example.test",
        }
        payload = OrderRequest(
            quote_token=quote["quote_token"],
            selected_groups=[quote["groups"][0]["key"]],
            customer=customer,
            idempotency_key=f"sf-order-{n}",
        )
        result = await create_orders(m2_session, payload, secret)
        ref = result["orders"][0]["reference"]
        payment = await initialize_payment(
            m2_session,
            ref,
            customer["phone_number"],
            Decimal(100 * quantity),
            f"sf-payment-{n}",
            MockPaymentProvider(),
        )
        p = await m2_session.scalar(
            select(Payment).where(Payment.reference == payment["payment_reference"])
        )
        await apply_verified_result(
            m2_session,
            p.id,
            VerificationResult(
                p.reference,
                "success",
                10000 * quantity,
                "NGN",
                f"provider-{n}",
                paid_at=now,
            ),
        )
    detail = await public_product("payment-clock", m2_session)
    progress = detail["offers"][0]["progress"]
    assert progress == (
        {"threshold_met": met, "qualified_quantity": 10}
        if mode == "pooled"
        else {"threshold_met": met}
    )
    batch.closes_at = datetime.now(UTC)
    await m2_session.flush()
    await close_batch(m2_session, batch.id, None)
    orders = list(
        await m2_session.scalars(
            select(Order).where(Order.moq_campaign_id == campaign.id)
        )
    )
    assert len(orders) == 3
    assert all(
        o.procurement_qualified_at is not None
        if met
        else o.status == "awaiting_moq_resolution"
        for o in orders
    )
