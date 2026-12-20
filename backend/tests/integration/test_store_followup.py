"""Synthetic checks for storefront, staff projections and the worker boundary."""

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from hashlib import sha256
from uuid import uuid4

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select
from sqlalchemy.orm import selectinload

from app.core.config import Settings
from app.core.exceptions import ConflictError, ResourceNotFoundError
from app.db.session import get_db
from app.main import create_app
from app.modules.customers.models import Customer
from app.modules.identity.dependencies import current_user
from app.modules.identity.models import Permission, Role, User
from app.modules.notifications.provider import MockNotificationProvider
from app.modules.notifications.webhook_router import apply_preference
from app.modules.notifications.worker import process_notification_work
from app.modules.orders.models import Order
from app.modules.orders.receipt import ensure_pdf
from app.modules.orders.schemas import OrderRequest, QuoteRequest
from app.modules.orders.service import create_orders, make_quote
from app.modules.orders.store_config import documents
from app.modules.payments.models import Payment
from app.modules.payments.provider import VerificationResult
from app.modules.payments.service import apply_verified_result
from app.modules.pricing.fx import Observation, refresh, validate
from app.modules.pricing.models import ExchangeRate
from app.modules.pricing.service import set_manual_rate
from app.modules.procurement.models import ProcurementBatch
from tests.integration.test_payments_m5 import pending_stock_order

pytest_plugins = ("tests.integration.m2_fixtures",)
pytestmark = pytest.mark.asyncio


async def test_policy_snapshot_stale_consent_and_idempotent_replay(m2_session):
    order, item, variant, _ = await pending_stock_order(m2_session)
    variant.stock_quantity = 3
    await m2_session.commit()
    config = Settings(
        _env_file=None, policy_effective_date="2025-01-01", jwt_secret="q" * 40
    )
    quote = await make_quote(
        m2_session,
        QuoteRequest(
            items=[{"offer_id": item.offer_id, "quantity": 1}],
            fulfilment_method="pickup",
        ),
        config.jwt_secret,
    )
    docs = documents(config)
    payload = {
        "customer": {
            "full_name": "Test Buyer",
            "email": "buyer@example.test",
            "phone_number": order.customer_phone,
        },
        "idempotency_key": "followup-order",
        "selected_groups": ["in_stock"],
        "quote_token": quote["quote_token"],
    }
    acceptance = {
        "agreed": True,
        "terms": docs["terms"]["version"],
        "refunds": docs["refunds"]["version"],
    }

    async def place(proof):
        return await create_orders(
            m2_session,
            OrderRequest(**payload, acceptance=proof),
            config.jwt_secret,
            checkout_config=config,
        )

    for invalid in (
        None,
        {**acceptance, "agreed": False},
        {**acceptance, "refunds": "0" * 64},
    ):
        with pytest.raises(ConflictError):
            await place(invalid)
    result = await place(acceptance)
    config.policy_effective_date = "2025-02-01"
    assert await place(acceptance) == result
    snapshot, stamp = (
        await m2_session.execute(
            select(Order.accepted_documents, Order.accepted_at).where(
                Order.reference == result["orders"][0]["reference"]
            )
        )
    ).one()
    assert snapshot["terms"] == docs["terms"] and stamp.tzinfo


async def test_delivery_uses_identical_private_receipt(m2_session):
    order, _, _, payment = await pending_stock_order(m2_session)
    customer = await m2_session.get(Customer, order.customer_id)
    customer.whatsapp_consent_at = datetime.now(UTC)
    await m2_session.flush()
    config = Settings(_env_file=None, whatsapp_document_templates=["payment_confirmed"])
    proof = VerificationResult(payment.reference, "success", 10000, "NGN", "followup")
    for _ in range(2):
        await apply_verified_result(m2_session, payment.id, proof)
    with pytest.raises(ResourceNotFoundError):
        await ensure_pdf(m2_session, payment.id, config, uuid4())
    provider = MockNotificationProvider()
    for expected in (1, 0):
        assert (
            await process_notification_work(
                m2_session,
                provider,
                {"payment_confirmed": "payment_confirmed"},
                config=config,
            )
            == expected
        )
    identifier = await m2_session.scalar(select(Payment.id))
    pdf = await ensure_pdf(m2_session, identifier, config)
    assert pdf.startswith(b"%PDF") and provider.documents == [pdf]
    assert sha256(pdf).hexdigest() == await m2_session.scalar(
        select(Payment.receipt_sha256)
    )


async def test_stop_overrides_delayed_consent(m2_session):
    order, _, _, _ = await pending_stock_order(m2_session)
    customer = await m2_session.get(Customer, order.customer_id)
    now = int(datetime.now(UTC).timestamp())
    customer.created_at = datetime.now(UTC) - timedelta(days=1)
    await m2_session.flush()
    for stamp, text in [
        (now - 2, "START SPH UPDATES"),
        (now - 1, "STOP"),
        (now - 2, "START SPH UPDATES"),
    ]:
        await apply_preference(
            m2_session,
            {
                "type": "text",
                "from": order.customer_phone[1:],
                "timestamp": stamp,
                "text": {"body": text},
            },
        )
        if text == "STOP":
            assert customer.whatsapp_changed_at is not None
    assert customer.whatsapp_consent_at is None


async def test_fx_pair_validation_and_manual_race(m2_session):
    await pending_stock_order(m2_session)
    user = await m2_session.scalar(select(User.id))
    await set_manual_rate(m2_session, "USD", Decimal(1500), "owner", user)
    now = datetime.now(UTC)
    for bad in (
        Observation("NGN", "USD", Decimal(1), now),
        Observation("USD", "NGN", Decimal("NaN"), now),
        Observation("USD", "NGN", Decimal(1), now - timedelta(days=2)),
    ):
        with pytest.raises(ValueError):
            validate(bad, "USD", 120)

    class Fixture:
        name = "fixture"
        currencies = frozenset({"USD"})

        async def observe(self, code):
            assert not m2_session.in_transaction()
            await set_manual_rate(m2_session, code, Decimal(1530), "new override", user)
            return Observation(code, "NGN", Decimal(1550), now)

    with pytest.raises(ValueError, match="Refresh failed"):
        await refresh(m2_session, Fixture(), "USD", actor=user, activate=True)
    current = await m2_session.scalar(
        select(ExchangeRate).where(ExchangeRate.is_active.is_(True))
    )
    assert current.source_type == "manual" and current.rate == 1530


async def test_read_paths_and_supplier_exports(m2_session):
    order, item, _variant, payment = await pending_stock_order(m2_session)
    owner = await m2_session.scalar(
        select(User).options(selectinload(User.role).selectinload(Role.permissions))
    )
    owner.role.permissions = [
        Permission(code=c)
        for c in (
            "orders.read",
            "customers.read",
            "customers.orders.read",
            "batches.read",
            "reports.procurement.read",
            "notifications.read",
            "payments.read",
        )
    ]
    batch = ProcurementBatch(
        reference="FOLLOWUP-SEA",
        name="Sea",
        shipping_method="sea",
        status="open",
        closes_at=datetime.now(UTC) + timedelta(days=3),
        created_by=owner.id,
    )
    m2_session.add(batch)
    await m2_session.flush()
    order.batch_id = batch.id
    order.purchase_type = "preorder"
    item.reservation_status = "not_required"
    await m2_session.flush()
    await apply_verified_result(
        m2_session,
        payment.id,
        VerificationResult(
            payment.reference,
            "success",
            10000,
            "NGN",
            "followup-reads",
            paid_at=datetime.now(UTC),
        ),
    )
    app = create_app(Settings(_env_file=None, jwt_secret="z" * 40))

    async def db():
        yield m2_session

    async def staff():
        return await m2_session.scalar(
            select(User).options(selectinload(User.role).selectinload(Role.permissions))
        )

    app.dependency_overrides[get_db] = db
    app.dependency_overrides[current_user] = staff
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://testserver/api/v1/"
    ) as client:
        for path in (
            "admin/orders?search=A",
            "customers/" + str(order.customer_id) + "/orders",
            "admin/notifications?limit=20&offset=0",
        ):
            response = await client.get(path)
            assert response.status_code == 200 and response.json()["total"] == 1, (
                response.text
            )
        for path in ("orders?offset=20", "notifications?offset=20"):
            assert (await client.get("admin/" + path)).json()["items"] == []
        assert (await client.get(f"admin/orders/{order.id}")).json()[
            "reference"
        ] == order.reference
        assert len((await client.get(f"admin/batches/{batch.id}/orders")).json()) == 1
        base = "admin/reports/procurement-summary"
        response = await client.get(base, params={"batch_id": str(batch.id)})
        assert response.status_code == 200 and order.customer_name not in response.text
        for extension in ("", ".xlsx", ".pdf"):
            export = await client.get(
                base + "/export" + extension, params={"batch_id": str(batch.id)}
            )
            assert export.status_code == 200 and len(export.content) > 30
        receipt = await client.get(f"admin/payments/{payment.id}/receipt")
        assert receipt.content == await ensure_pdf(
            m2_session, payment.id, app.state.settings
        )


async def test_signed_subscription_and_media_upload(m2_session):
    import hmac
    import json

    from httpx import MockTransport, Response

    from app.modules.notifications.provider import MetaNotificationProvider

    order, _, _, _ = await pending_stock_order(m2_session)
    customer = await m2_session.get(Customer, order.customer_id)
    customer.created_at = datetime.now(UTC) - timedelta(days=2)
    await m2_session.commit()
    config = Settings(
        _env_file=None,
        whatsapp_phone_number_id="123",
        whatsapp_app_secret="mock-signature",
    )
    app = create_app(config)

    async def db():
        yield m2_session

    app.dependency_overrides[get_db] = db
    message = {
        "type": "text",
        "from": order.customer_phone[1:],
        "timestamp": int(datetime.now(UTC).timestamp()),
        "text": {"body": "START SPH UPDATES"},
    }
    value = {"metadata": {"phone_number_id": "123"}, "messages": [message]}
    raw = json.dumps(
        {
            "object": "whatsapp_business_account",
            "entry": [{"changes": [{"value": value}]}],
        }
    ).encode()
    signature = hmac.new(config.whatsapp_app_secret.encode(), raw, "sha256").hexdigest()
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://testserver/api/v1/"
    ) as client:
        assert (await client.post("webhooks/whatsapp", content=raw)).status_code == 403
        assert (
            await client.post(
                "webhooks/whatsapp",
                content=raw,
                headers={"x-hub-signature-256": "sha256=" + signature},
            )
        ).status_code == 200
    assert (
        customer.whatsapp_verified_at
        and customer.whatsapp_consent_at == customer.whatsapp_verified_at
    )
    calls = []

    def transport(request):
        calls.append(request.url.path)
        if request.url.path.endswith("/media"):
            assert b"%PDF-sample" in request.content
            return Response(200, json={"id": "345"})
        assert (
            json.loads(request.content)["template"]["components"][0]["parameters"][0][
                "document"
            ]["id"]
            == "345"
        )
        return Response(200, json={"messages": [{"id": "wamid.test"}]})

    async with AsyncClient(
        transport=MockTransport(transport), base_url="https://example.test"
    ) as client:
        provider = MetaNotificationProvider("fixture", "123", "v27.0", client)
        await provider.send(
            order.customer_phone,
            "payment_confirmed",
            "en_US",
            ["test"],
            document=b"%PDF-sample",
        )
    assert calls == ["/v27.0/123/media", "/v27.0/123/messages"]


async def test_unity_price_and_newer_automatic_rates(m2_session):
    from app.modules.offers.models import PurchaseOffer
    from app.modules.pricing.models import CurrencySettings
    from app.modules.pricing.service import price_snapshot

    _, item, _, _ = await pending_stock_order(m2_session)
    offer = await m2_session.get(PurchaseOffer, item.offer_id)
    result = await price_snapshot(
        m2_session,
        offer,
        {
            "pricing_mode": "dynamic",
            "supplier_currency": "NGN",
            "supplier_price": Decimal("4200.00"),
        },
    )
    assert result["inputs"]["selling_price"] == "4200.00"
    assert result["inputs"]["exchange_rate_id"] is None
    await set_manual_rate(m2_session, "CNY", Decimal(200), "owner", offer.created_by)

    class Fixture:
        name = "procurement-fixture"
        currencies = frozenset({"CNY"})

        async def observe(self, code):
            return Observation(code, "NGN", Decimal(210), datetime.now(UTC))

    await refresh(m2_session, Fixture(), "CNY", actor=offer.created_by, activate=True)
    setting = await m2_session.get(CurrencySettings, "CNY")
    assert (
        setting.update_mode == "automatic"
        and setting.next_refresh_at > setting.last_success_at
    )
