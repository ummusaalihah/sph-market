from datetime import UTC, datetime, timedelta
from decimal import Decimal
from io import BytesIO
from zipfile import ZipFile

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import func, select
from sqlalchemy.orm import selectinload

from app.core.config import Settings
from app.db.session import get_db
from app.main import create_app
from app.modules.audit.models import AuditLog
from app.modules.identity.dependencies import current_user
from app.modules.identity.models import Permission, Role, User
from app.modules.payments.models import Payment
from app.modules.reporting.service import financial_report
from tests.integration.test_payments_m5 import pending_stock_order

pytest_plugins = ("tests.integration.m2_fixtures",)
pytestmark = pytest.mark.asyncio


async def test_known_fee_subset_matches_sources(m2_session):
    s = m2_session
    order, _, _, p = await pending_stock_order(s)
    order.status = "confirmed"
    order.total_amount = order.subtotal = Decimal(90300)
    now = datetime.now(UTC)
    p.provider = "paystack"
    p.amount = p.applied_amount = Decimal(77700)
    p.actual_received_amount = Decimal("79492.43")
    p.actual_received_currency = "NGN"
    p.provider_fee = Decimal("1792.43")
    p.status = "successful"
    p.verified_at = p.paid_at = p.applied_at = now
    s.add(
        Payment(
            order_id=order.id,
            provider="mock",
            currency="NGN",
            reference="PAID-WITHOUT-FEES",
            amount=Decimal(6300),
            financial_version=1,
            checkout_email=order.customer_email,
            actual_received_amount=Decimal(6300),
            actual_received_currency="NGN",
            applied_amount=Decimal(6300),
            status="successful",
            verified_at=now,
            paid_at=now,
            applied_at=now,
        )
    )
    await s.commit()
    window = (now - timedelta(days=1), now + timedelta(days=1))
    report = await financial_report(s, *window)
    for key, amount in {
        "verified_cash_received": "85792.43",
        "accepted_applied_payments": "84000.00",
        "net_receipts": "77700.00",
        "receipts_without_fee_data": "6300.00",
        "buyer_fees": "1792.43",
        "collectible_balances": "6300.00",
        "part_paid_orders": "90300.00",
        "business_fees": "0.00",
        "bank_settlements": None,
    }.items():
        assert report[report["metrics"][key]["scope"]][key]["NGN"] == amount
        if amount and Decimal(amount) > 0:
            detail = await financial_report(s, *window, metric=key, currency="NGN")
            assert sum(Decimal(row["amount"]) for row in detail["items"]) == Decimal(
                amount
            )
    past = await financial_report(s, now - timedelta(days=3), now - timedelta(days=2))
    assert past["current"] == report["current"]
    assert past["period"]["verified_cash_received"]["NGN"] == "0.00"


async def test_profit_cost_updates_permissions_and_exports(m2_session):
    s = m2_session
    order, item, _, _ = await pending_stock_order(s)
    user = await s.scalar(
        select(User).options(selectinload(User.role).selectinload(Role.permissions))
    )
    user.role.name = "owner"
    user.role.permissions = [Permission(code="financial_reports.read")]
    order.status = "completed"
    order.completed_at = datetime.now(UTC)
    item.estimated_unit_cost = Decimal(50)
    await s.commit()
    app = create_app(Settings(database_url="", _env_file=None, jwt_secret="a" * 40))

    async def db():
        yield s

    app.dependency_overrides[get_db] = db
    app.dependency_overrides[current_user] = lambda: user
    async with AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://testserver/api/v1/admin/reports/",
    ) as c:
        path = f"financial/orders/{order.id}/costs"
        before = (await c.get("financial")).json()
        assert before["period"]["gross_profit"]["NGN"] is None
        assert before["period"]["estimated_goods_cost"]["NGN"] == "50.00"
        body = {
            "goods": "60.25",
            "freight": "10.00",
            "other": "0",
            "currency": "NGN",
            "version": 0,
        }
        for _ in range(2):
            result = await c.patch(path, json=body)
            assert result.status_code == 200, result.text
        assert (
            await s.scalar(
                select(func.count())
                .select_from(AuditLog)
                .where(AuditLog.action == "financial.costs.update")
            )
            == 1
        )
        assert (await c.patch(path, json={**body, "other": "1"})).status_code == 409
        assert (await c.patch(path, json={**body, "other": "-1"})).status_code == 422
        after = (await c.get("financial")).json()
        assert after["period"]["gross_profit"]["NGN"] == "29.75"
        assert after["period"]["gross_margin"]["NGN"] == "29.75"
        assert after["coverage"]["NGN"]["missing"] == 0
        assert (await c.get("financial?metric=completed_sales")).json()["items"][0][
            "costs"
        ]["version"] == 1
        csv = await c.get("financial/export")
        assert (
            "Gross profit,NGN,29.75" in csv.text
            and "Bank deposits,NGN,Unknown" in csv.text
        )
        sheet = await c.get("financial/export.xlsx")
        with ZipFile(BytesIO(sheet.content)) as f:
            data = f.read("xl/worksheets/sheet1.xml")
            assert (
                b"Gross profit" in data
                and b"<v>29.75</v>" in data
                and b"Explanation" in data
            )
        user.role.name = "worker"
        assert (await c.patch(path, json=body)).status_code == 403
        assert (await c.get("financial?metric=completed_sales")).status_code == 403
