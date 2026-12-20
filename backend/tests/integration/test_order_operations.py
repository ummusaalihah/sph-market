from datetime import UTC, datetime, timedelta
from decimal import Decimal
from io import BytesIO
from zipfile import ZipFile

import pytest

from app.modules.orders.service import release_expired_unpaid
from app.modules.orders.worklist import order_set, worklist
from app.modules.payments.provider import VerificationResult
from app.modules.payments.service import apply_verified_result
from app.modules.reporting.order_files import order_file
from app.modules.reporting.service import dashboard_overview, financial_report
from tests.integration.test_payments_m5 import pending_stock_order

pytest_plugins = ("tests.integration.m2_fixtures",)
pytestmark = pytest.mark.asyncio


async def test_verified_buyer_fee_and_previous_review(m2_session):
    order, item, _, p = await pending_stock_order(m2_session)
    p.provider = "paystack"
    await m2_session.flush()
    proof = {
        "reference": p.reference,
        "status": "success",
        "currency": "NGN",
        "amount_kobo": 10200,
        "transaction_id": "verified-fee",
    }
    for fee, requested in [
        (None, 10000),
        (199, 10000),
        (201, 10000),
        (200, None),
        (200, 10200),
    ]:
        await apply_verified_result(
            m2_session,
            p.id,
            VerificationResult(**proof, fee_kobo=fee, requested_kobo=requested),
        )
        assert p.requires_review and p.applied_amount == 0
        assert order.status == "pending" and item.reservation_status == "reserved"
    assert (await worklist(m2_session, order_set(), "review", 20, 0))["total"] == 1
    for _ in range(2):
        await apply_verified_result(
            m2_session,
            p.id,
            VerificationResult(**proof, fee_kobo=200, requested_kobo=10000),
        )
    assert p.actual_received_amount == Decimal(102) and p.provider_fee == 2
    assert (
        p.applied_amount == 100
        and not p.requires_review
        and order.status == "confirmed"
    )
    assert item.reservation_status == "committed"
    now = datetime.now(UTC)
    start, end = now - timedelta(days=1), now + timedelta(days=1)
    report = await financial_report(m2_session, start, end)
    assert report["period"]["net_receipts"]["NGN"] == "100.00"
    overview = await dashboard_overview(m2_session, start, end)
    assert overview["top_variants"][0]["units"] == 1
    assert overview["payment_reconciliation_count"] == 0


async def test_export_and_groups_follow_filters(m2_session):
    order, item, _, _p = await pending_stock_order(m2_session)
    q = order_set(product=item.sku.lower(), payment_state="Verifying", method="pickup")
    result = await worklist(m2_session, q, None, 20, 0)
    assert result["total"] == 1 and result["items"][0]["lines"][0]["quantity"] == 1
    assert result["items"][0]["outstanding_balance"] == "100.00"
    for group in [
        "variant_id",
        "customer_id",
        "batch_id",
        "campaign_id",
        "shipping",
        "purchase_type",
    ]:
        groups = await worklist(m2_session, q, None, 20, 0, group)
        assert groups["items"][0]["units"] == 1
    data = await order_file(m2_session, q, None, "orders", "xlsx", 10000)
    with ZipFile(BytesIO(data.body)) as workbook:
        assert (
            len([s for s in workbook.namelist() if s.startswith("xl/worksheets/")]) == 5
        )
        assert order.reference.encode() in workbook.read("xl/worksheets/sheet1.xml")
        assert item.sku.encode() in workbook.read("xl/worksheets/sheet2.xml")
    csv = await order_file(m2_session, q, "ready", "orders", "csv", 10000)
    assert order.reference.encode() not in csv.body
    assert (
        await release_expired_unpaid(
            m2_session, now=order.quote_expires_at + timedelta(minutes=1)
        )
        == 0
    )
    assert item.reservation_status == "reserved"


async def test_declined_attempt_releases_stock_only_once(m2_session):
    order, item, variant, payment = await pending_stock_order(m2_session)
    payment.status = "failed"
    await m2_session.flush()
    late = order.quote_expires_at + timedelta(minutes=1)
    assert await release_expired_unpaid(m2_session, now=late) == 1
    assert await release_expired_unpaid(m2_session, now=late) == 0
    assert item.reservation_status == "released" and order.status == "expired"
    assert variant.stock_quantity == 1


async def test_export_requires_both_permissions(m2_session):
    from httpx import ASGITransport, AsyncClient

    from app.core.config import Settings
    from app.db.session import get_db
    from app.main import create_app
    from app.modules.identity.dependencies import current_user
    from app.modules.identity.models import Permission, Role, User

    order, item, _, _ = await pending_stock_order(m2_session)
    app = create_app(Settings(database_url="", test_database_url="", _env_file=None))

    async def db_override():
        yield m2_session

    reader = User(
        role=Role(name="worker", permissions=[Permission(code="reports.orders.read")])
    )
    app.dependency_overrides[get_db] = db_override
    app.dependency_overrides[current_user] = lambda: reader
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://testserver"
    ) as client:
        url = "/api/v1/admin/reports/orders/export?view=items&queue=verifying"
        assert (await client.get(url)).status_code == 403
        reader.role.permissions.append(Permission(code="orders.read"))
        response = await client.get(url)
        assert response.status_code == 200
        assert order.reference in response.text and item.sku in response.text
        assert order.customer_email not in response.text
        grouped = await client.get("/api/v1/admin/orders?group_by=variant_id")
        assert grouped.json()["items"][0]["orders"] == 1
