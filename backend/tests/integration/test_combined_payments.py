from datetime import UTC, datetime, timedelta
from decimal import Decimal
from uuid import uuid4

import pytest
from sqlalchemy import select

from app.core.exceptions import ConflictError, ResourceNotFoundError
from app.modules.identity.models import User
from app.modules.offers.models import PurchaseOffer
from app.modules.orders.models import Order, OrderItem
from app.modules.payments.models import Payment
from app.modules.payments.provider import MockPaymentProvider, VerificationResult
from app.modules.payments.service import (
    apply_verified_result,
    credited_amount,
    initialize_allocations,
)
from app.modules.procurement.models import MoqCampaign, ProcurementBatch
from tests.integration.test_payments_m5 import pending_stock_order

pytest_plugins = ("tests.integration.m2_fixtures",)
pytestmark = pytest.mark.asyncio
digest = "a" * 64


async def basket(s):
    stock, item, variant, old = await pending_stock_order(s)
    old.status = "failed"
    stock.guest_digest = digest
    uid = await s.scalar(select(User.id))
    now = datetime.now(UTC)
    batch = ProcurementBatch(
        reference="COMBO",
        name="Air",
        shipping_method="air",
        status="open",
        opens_at=now - timedelta(days=1),
        closes_at=now + timedelta(days=2),
        created_by=uid,
    )
    campaign = MoqCampaign(
        batch=batch,
        name="Group",
        min_quantity=2,
        qualification_mode="pooled",
        status="open",
        created_by=uid,
    )
    s.add_all([batch, campaign])
    await s.flush()
    orders = [stock]
    for kind, n in [("preorder", 200), ("moq", 300)]:
        cid = campaign.id if kind == "moq" else None
        order = Order(
            reference=uuid4().hex.upper(),
            customer_id=stock.customer_id,
            batch_id=batch.id,
            moq_campaign_id=cid,
            purchase_type=kind,
            source="web",
            status="pending",
            fulfilment_method="pickup",
            currency="NGN",
            subtotal=Decimal(n),
            shipping_total=Decimal(0),
            total_amount=Decimal(n),
            required_deposit_percentage=Decimal(50),
            refund_percentage=Decimal(90),
            customer_name=stock.customer_name,
            customer_phone=stock.customer_phone,
            customer_email=stock.customer_email,
            guest_digest=digest,
            idempotency_key=uuid4().hex,
            idempotency_scope="web",
            request_fingerprint="a" * 64,
            quote_expires_at=now + timedelta(minutes=15),
        )
        offer = PurchaseOffer(
            variant_id=variant.id,
            batch_id=batch.id,
            moq_campaign_id=cid,
            purchase_type=kind,
            selling_price=Decimal(n),
            is_active=True,
            created_by=uid,
        )
        s.add_all([order, offer])
        await s.flush()
        s.add(
            OrderItem(
                order_id=order.id,
                offer_id=offer.id,
                variant_id=variant.id,
                product_name="Clock",
                variant_name="Black",
                variant_attributes={},
                sku=variant.sku,
                quantity=1,
                unit_price=Decimal(n),
                unit_shipping_fee=Decimal(0),
                reservation_status="not_required",
            )
        )
        orders.append(order)
    await s.commit()
    return (
        orders,
        item,
        {o.reference: Decimal(n) for o, n in zip(orders, [100, 140, 210], strict=True)},
    )


async def start(s, shares, key="combo-key", device=digest):
    return await initialize_allocations(
        s, shares, sum(shares.values()), key, MockPaymentProvider(), digest=device
    )


async def verify(s, result, amount=45000, status="success"):
    ref = result["payment_reference"]
    rows = list(
        await s.scalars(select(Payment).where(Payment.combined_reference == ref))
    )
    child = next(p for p in rows if p.reference != ref)
    proof = VerificationResult(
        reference=ref,
        status=status,
        amount_kobo=amount,
        currency="NGN",
        transaction_id="txn-" + ref,
        paid_at=datetime.now(UTC),
    )
    await apply_verified_result(s, child.id, proof)
    return rows


async def test_combined_checkout_and_balances(m2_session):
    s = m2_session
    orders, item, shares = await basket(s)
    result = await start(s, shares)
    assert result["amount"] == "450.00"
    assert result == await start(s, dict(reversed(shares.items())))
    with pytest.raises(ConflictError):
        await start(s, shares, "new-attempt")
    await verify(s, result)
    rows = await verify(s, result)
    assert sum(p.actual_received_amount or 0 for p in rows) == 450
    assert [await credited_amount(s, o.id) for o in orders] == [100, 140, 210]
    assert item.reservation_status == "committed"
    assert all(o.status == "confirmed" for o in orders)
    from app.modules.reporting.service import activity_series, financial_report

    now = datetime.now(UTC)
    window = (now - timedelta(days=1), now + timedelta(days=1))
    report = (await financial_report(s, *window))["period"]
    assert Decimal(report["verified_cash_received"]["NGN"]) == 450
    assert Decimal(report["accepted_applied_payments"]["NGN"]) == 450
    activity = (await activity_series(s, *window))["days"]
    assert sum(d["accepted_payments"] for d in activity) == 1
    second = await start(
        s,
        {orders[1].reference: Decimal(60), orders[2].reference: Decimal(90)},
        "balances",
    )
    await verify(s, second, 15000)
    assert [await credited_amount(s, o.id) for o in orders] == [100, 200, 300]


@pytest.mark.parametrize(
    "scenario", ["short", "changed", "failed", "abandoned", "pending"]
)
async def test_no_partial_credit(m2_session, scenario):
    s = m2_session
    orders, item, shares = await basket(s)
    result = await start(s, shares)
    if scenario == "changed":
        orders[-1].financial_version += 1
        await s.commit()
    review = scenario in {"short", "changed"}
    rows = await verify(
        s,
        result,
        44999 if scenario == "short" else 45000,
        "success" if review else scenario,
    )
    assert len(rows) == 3
    assert all(p.applied_amount == 0 and p.requires_review == review for p in rows)
    assert item.reservation_status == "reserved"
    assert all(o.status == "pending" for o in orders)


async def test_invalid_member_blocks_entire_checkout(m2_session):
    s = m2_session
    orders, _, shares = await basket(s)
    with pytest.raises(ResourceNotFoundError):
        await start(s, shares, device="b" * 64)
    for order, amount in zip(orders, [99, 99, 149], strict=True):
        with pytest.raises(ConflictError):
            await start(s, {**shares, order.reference: Decimal(amount)})
    orders[-1].quote_expires_at = datetime.now(UTC) - timedelta(minutes=1)
    await s.commit()
    with pytest.raises(ConflictError):
        await start(s, shares)
    assert not await s.scalar(
        select(Payment.id).where(Payment.combined_reference.is_not(None))
    )


async def test_device_checkout_returns_all_allocations_and_individual_receipts(
    m2_session,
):
    from httpx import ASGITransport, AsyncClient

    from app.core.config import Settings
    from app.db.session import get_db
    from app.main import create_app
    from app.modules.orders.guest import active

    origin = "http://testserver"
    secret = "x" * 40
    app = create_app(
        Settings(
            _env_file=None,
            jwt_secret=secret,
            trusted_origins=[origin],
            payment_provider="mock",
        )
    )

    async def override():
        yield m2_session

    app.dependency_overrides[get_db] = override
    root = "/api/v1/guest/"
    async with AsyncClient(
        transport=ASGITransport(app=app),
        base_url=origin,
        headers={"origin": origin, "X-SPH-Guest": "1"},
    ) as c:
        await c.post(root + "session")
        orders, _, shares = await basket(m2_session)
        for order in orders:
            order.guest_digest = active(secret, c.cookies["sph_guest"])
        await m2_session.commit()
        body = {
            "order_reference": orders[0].reference,
            "amount": "450.00",
            "allocations": [
                {"order_reference": ref, "amount": str(n)} for ref, n in shares.items()
            ],
            "idempotency_key": "guest-combo",
        }
        response = await c.post(root + "pay", json=body)
        assert response.status_code == 201, response.text
        ref = {"payment_reference": response.json()["payment_reference"]}
        history = (await c.post(root + "orders", json={})).json()
        assert (
            sum(bool(a["resume_url"]) for o in history["items"] for a in o["attempts"])
            == 1
        )
        assert (
            await c.post(root + "mock", json={**ref, "outcome": "successful"})
        ).status_code == 200
        checked = await c.post(root + "verify", json=ref)
        assert checked.status_code == 200, checked.text
        assert {
            row["reference"]: Decimal(row["credited"])
            for row in checked.json()["allocations"]
        } == shares
        for item in (await c.post(root + "orders", json={})).json()["items"]:
            applied = [a for a in item["attempts"] if a["receipt"]]
            assert (
                len(applied) == 1
                and applied[0]["combined_reference"] == ref["payment_reference"]
            )
            receipt = await c.post(
                root + "receipt",
                json={"payment_reference": applied[0]["reference"]},
            )
            assert receipt.content.startswith(b"%PDF")


async def test_earliest_deadline_stops_resume_and_flags_group(m2_session):
    from app.modules.orders.guest import history
    from app.modules.payments.worker import _flag_expired_unresolved

    orders, _, shares = await basket(m2_session)
    ref = (await start(m2_session, shares))["payment_reference"]
    rows = list(
        await m2_session.scalars(
            select(Payment).where(Payment.combined_reference == ref)
        )
    )
    anchor = next(p for p in rows if p.reference == ref)
    other = next(o for o in orders if o.id != anchor.order_id)
    other.quote_expires_at = datetime.now(UTC) - timedelta(seconds=2)
    anchor.reconcile_attempts = 5
    await m2_session.commit()
    items = (await history(m2_session, digest, "all", 0))["items"]
    assert len(items) == 3 and not any(
        a["resume_url"] for o in items for a in o["attempts"]
    )
    await _flag_expired_unresolved(m2_session, anchor)
    assert all(
        p.requires_review
        and p.reconciliation_reason == "unresolved_at_payment_deadline"
        for p in rows
    )


async def test_failed_group_buy_refunds_only_its_share(m2_session):
    from unittest.mock import AsyncMock

    from app.modules.payments.provider import RefundResult
    from app.modules.refunds.models import RefundTransaction
    from app.modules.refunds.service import (
        apply_refund_result,
        approve_refund,
        queue_refund,
        refund_for_order,
    )
    from app.modules.refunds.worker import process_refund_work

    s = m2_session
    orders, _, shares = await basket(s)
    result = await start(s, shares)
    await verify(s, result)
    ref = result["payment_reference"]
    group = orders[-1]
    campaign = await s.get(MoqCampaign, group.moq_campaign_id)
    campaign.status = "unsuccessful"
    campaign.closed_at = datetime.now(UTC)
    group.status = "awaiting_moq_resolution"
    uid = campaign.created_by
    await s.commit()
    refund = await refund_for_order(
        s, group.id, "moq_failure", "Group minimum missed", uid
    )
    assert refund.refund_amount == 210
    await approve_refund(s, refund.id, uid)
    await queue_refund(s, refund.id, uid)
    provider = MockPaymentProvider()
    provider.initiate_refund = AsyncMock(wraps=provider.initiate_refund)
    assert await process_refund_work(s, provider) == 1
    row = await s.scalar(
        select(RefundTransaction).where(RefundTransaction.refund_id == refund.id)
    )
    provider.initiate_refund.assert_awaited_once_with(row.reference, ref, 21000)
    proof = RefundResult(
        row.reference, "processed", 21000, "NGN", "refund-test", ref, "txn-" + ref
    )
    await apply_refund_result(s, row.id, proof)
    assert [await credited_amount(s, o.id) for o in orders] == [100, 140, 0]
