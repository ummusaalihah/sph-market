from decimal import Decimal
from types import SimpleNamespace

import httpx
import pytest

from app.core.exceptions import ConflictError
from app.modules.payments.provider import (
    MockPaymentProvider,
    PaystackPaymentProvider,
    RefundResult,
)
from app.modules.payments.service import validate_payment_amount
from app.modules.refunds.service import validated_allocations


def test_rollover_credit_reduces_required_initial_payment_shortfall():
    assert validate_payment_amount(
        purchase_type="moq",
        total=Decimal("100.00"),
        credited=Decimal("20.00"),
        proposed=Decimal("30.00"),
        deposit_percentage=Decimal(50),
    ) == Decimal("30.00")
    with pytest.raises(ValueError):
        validate_payment_amount(
            purchase_type="moq",
            total=Decimal("100.00"),
            credited=Decimal("20.00"),
            proposed=Decimal("29.99"),
            deposit_percentage=Decimal(50),
        )


def test_rollover_allocation_rejects_duplicate_or_mismatched_payment_value():
    payment_id = "00000000-0000-0000-0000-000000000001"
    allocation = {
        "payment_id": payment_id,
        "amount": "10.00",
        "allocated_at": "2026-12-14T10:00:00+00:00",
    }
    with pytest.raises(ConflictError):
        validated_allocations(
            SimpleNamespace(
                payment_allocations=[allocation, allocation],
                credit_amount=Decimal("20.00"),
            )
        )
    with pytest.raises(ConflictError):
        validated_allocations(
            SimpleNamespace(
                payment_allocations=[allocation], credit_amount=Decimal("11.00")
            )
        )


@pytest.mark.asyncio
async def test_mock_refund_requires_explicit_verified_outcome():
    provider = MockPaymentProvider()
    initiated = await provider.initiate_refund("refund_12345", "payment_12345", 1250)
    assert initiated.status == "pending"
    assert (await provider.verify_refund("refund_12345")).status == "pending"
    assert (
        await provider.initiate_refund("refund_12345", "payment_12345", 1250)
        == initiated
    )
    with pytest.raises(ValueError):
        await provider.initiate_refund("refund_12345", "payment_12345", 1251)
    provider.set_refund_verification(
        "refund_12345",
        RefundResult("refund_12345", "processed", 1250, "NGN", "42", "payment_12345"),
    )
    assert (await provider.verify_refund("refund_12345")).status == "processed"


@pytest.mark.asyncio
async def test_paystack_refund_uses_original_transaction_and_reference_lookup():
    def handle(request: httpx.Request) -> httpx.Response:
        assert request.headers["Authorization"] == "Bearer sk_test_example"
        if request.method == "POST":
            assert request.url.path == "/refund"
            assert (
                request.content
                == b'{"transaction":"payment_12345","amount":1250,"reference":"refund_12345"}'
            )
            return httpx.Response(
                200,
                json={
                    "status": True,
                    "data": {
                        "id": 42,
                        "reference": "refund_12345",
                        "status": "pending",
                        "amount": 1250,
                        "currency": "NGN",
                        "transaction": {"reference": "payment_12345"},
                    },
                },
            )
        assert request.url.path == "/refund"
        assert request.url.params["reference"] == "refund_12345"
        return httpx.Response(
            200,
            json={
                "status": True,
                "data": [
                    {
                        "id": 42,
                        "reference": "refund_12345",
                        "status": "processed",
                        "amount": 1250,
                        "currency": "NGN",
                        "transaction_reference": "payment_12345",
                    }
                ],
            },
        )

    async with httpx.AsyncClient(
        transport=httpx.MockTransport(handle), base_url="https://api.paystack.co"
    ) as client:
        provider = PaystackPaymentProvider("sk_test_example", client)
        initiated = await provider.initiate_refund(
            "refund_12345", "payment_12345", 1250
        )
        verified = await provider.verify_refund("refund_12345")
    assert initiated.status == "pending"
    assert verified == RefundResult(
        "refund_12345", "processed", 1250, "NGN", "42", "payment_12345"
    )
