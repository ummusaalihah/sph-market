
import httpx
import pytest

from app.core.config import Settings
from app.modules.payments.provider import (
    MockPaymentProvider,
    PaystackPaymentProvider,
    VerificationResult,
    select_payment_provider,
)


@pytest.mark.asyncio
async def test_mock_provider_never_reports_unconfigured_success():
    provider = MockPaymentProvider()
    initialized = await provider.initialize("m5-reference", "buyer@example.test", 5000, "NGN")
    assert initialized.reference == "m5-reference"
    assert (await provider.verify("m5-reference")).status == "pending"
    provider.set_verification("m5-reference", VerificationResult(
        reference="m5-reference", status="success", amount_kobo=5000,
        currency="NGN", transaction_id="mock-1",
    ))
    assert (await provider.verify("m5-reference")).status == "success"


@pytest.mark.asyncio
async def test_paystack_provider_uses_kobo_and_parses_verified_transaction():
    requests = []

    def handle(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        if request.url.path == "/transaction/initialize":
            assert request.headers["Authorization"] == "Bearer sk_test_example"
            assert request.content == b'{"email":"buyer@example.test","amount":5001,"currency":"NGN","reference":"m5-reference","callback_url":"https://www.sphmarket.com/payment/return"}'
            return httpx.Response(200, json={"status": True, "data": {"authorization_url": "https://checkout.paystack.com/mock", "access_code": "code", "reference": "m5-reference"}})
        assert request.url.path == "/transaction/verify/m5-reference"
        return httpx.Response(200, json={"status": True, "data": {"id": 4099260516, "status": "success", "reference": "m5-reference", "amount": 5001, "currency": "NGN", "channel": "card", "paid_at": "2026-12-13T12:00:00Z"}})

    async with httpx.AsyncClient(transport=httpx.MockTransport(handle), base_url="https://api.paystack.co") as client:
        provider = PaystackPaymentProvider("sk_test_example", client, callback_url="https://www.sphmarket.com/payment/return")
        initialized = await provider.initialize("m5-reference", "buyer@example.test", 5001, "NGN")
        result = await provider.verify("m5-reference")
    assert initialized.authorization_url == "https://checkout.paystack.com/mock"
    assert result.status == "success"
    assert result.amount_kobo == 5001
    assert result.transaction_id == "4099260516"
    assert len(requests) == 2


def test_production_paystack_requires_https_callback_url():
    config = Settings(
        app_env="production",
        payment_provider="paystack",
        paystack_secret_key="sk_test_example",
        paystack_callback_url="http://127.0.0.1:3000/payment/return",
        paystack_webhook_secrets=["whsec_test_example"],
    )

    with pytest.raises(RuntimeError, match="HTTPS Paystack callback URL"):
        select_payment_provider(config)
