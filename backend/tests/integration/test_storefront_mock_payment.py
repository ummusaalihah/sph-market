import pytest
from httpx import ASGITransport, AsyncClient

from app.core.config import Settings
from app.db.session import get_db
from app.main import create_app
from app.modules.payments.provider import MockPaymentProvider
from tests.integration.test_payments_m5 import pending_stock_order

pytest_plugins = ("tests.integration.m2_fixtures",)


@pytest.mark.asyncio
async def test_browser_mock_payment_requires_verified_guest_proof_and_development(m2_session):
    order, _, _, seeded = await pending_stock_order(m2_session)
    await m2_session.delete(seeded)
    await m2_session.flush()
    app = create_app(Settings(database_url="", test_database_url="", jwt_secret="x" * 32, app_env="development", payment_provider="mock", _env_file=None))
    app.state.payment_provider = MockPaymentProvider()

    async def db_override():
        yield m2_session

    app.dependency_overrides[get_db] = db_override
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://testserver") as client:
        created = await client.post("/api/v1/payments/initialize", json={"order_reference": order.reference, "phone_number": order.customer_phone, "amount": "100.00", "idempotency_key": "mock-browser-test"})
        assert created.status_code == 201, created.text
        reference = created.json()["payment_reference"]
        payload = {"order_reference": order.reference, "phone_number": order.customer_phone, "payment_reference": reference, "outcome": "successful"}
        denied = await client.post("/api/v1/payments/mock/outcome", json={**payload, "phone_number": "+2348039999999"})
        assert denied.status_code == 404
        outcome = await client.post("/api/v1/payments/mock/outcome", json=payload)
        assert outcome.status_code == 200, outcome.text
        assert outcome.json() == {"payment_reference": reference, "outcome": "successful"}
        verified = await client.post("/api/v1/payments/verify", json={"order_reference": order.reference, "phone_number": order.customer_phone, "payment_reference": reference})
        assert verified.status_code == 200, verified.text
        assert verified.json()["paid_amount"] == "100.00"
        assert verified.json()["outstanding_balance"] == "0.00"

    app.state.settings = Settings(database_url="", test_database_url="", jwt_secret="x" * 32, app_env="production", payment_provider="paystack", _env_file=None)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://testserver") as client:
        assert (await client.post("/api/v1/payments/mock/outcome", json=payload)).status_code == 404
