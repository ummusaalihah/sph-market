"""Provider payment timestamps must support unambiguous batch deadlines."""

import httpx
import pytest

from app.core.exceptions import ProviderUnavailableError
from app.modules.payments.provider import PaystackPaymentProvider


@pytest.mark.asyncio
async def test_paystack_rejects_payment_time_without_timezone():
    def response(_: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "status": True,
                "data": {
                    "id": 1,
                    "status": "success",
                    "reference": "m6-reference",
                    "amount": 5000,
                    "currency": "NGN",
                    "paid_at": "2026-12-14T10:00:00",
                },
            },
        )

    async with httpx.AsyncClient(
        transport=httpx.MockTransport(response), base_url="https://api.paystack.co"
    ) as client:
        provider = PaystackPaymentProvider("sk_test_example", client)
        with pytest.raises(ProviderUnavailableError):
            await provider.verify("m6-reference")
