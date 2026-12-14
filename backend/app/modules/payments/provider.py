from dataclasses import dataclass
from datetime import datetime
from typing import Protocol

import httpx

from app.core.exceptions import ProviderUnavailableError


@dataclass(frozen=True)
class InitializationResult:
    reference: str
    authorization_url: str
    access_code: str | None = None


@dataclass(frozen=True)
class VerificationResult:
    reference: str
    status: str
    amount_kobo: int | None
    currency: str | None
    transaction_id: str | None
    channel: str | None = None
    paid_at: datetime | None = None


class PaymentProvider(Protocol):
    name: str
    async def initialize(self, reference: str, email: str, amount_kobo: int, currency: str) -> InitializationResult: ...
    async def verify(self, reference: str) -> VerificationResult: ...


class MockPaymentProvider:
    """A deterministic local provider; success requires an explicit test result."""
    name = "mock"

    def __init__(self) -> None:
        self._results: dict[str, VerificationResult] = {}

    async def initialize(self, reference: str, email: str, amount_kobo: int, currency: str) -> InitializationResult:
        if amount_kobo <= 0 or currency != "NGN":
            raise ValueError("Invalid mock payment")
        self._results.setdefault(reference, VerificationResult(reference, "pending", None, currency, None))
        return InitializationResult(reference, f"mock://checkout/{reference}")

    async def verify(self, reference: str) -> VerificationResult:
        return self._results.get(reference, VerificationResult(reference, "unknown", None, None, None))

    def set_verification(self, reference: str, result: VerificationResult) -> None:
        if result.reference != reference:
            raise ValueError("Verification reference mismatch")
        self._results[reference] = result


class PaystackPaymentProvider:
    name = "paystack"
    def __init__(self, secret_key: str, client: httpx.AsyncClient | None = None) -> None:
        if not secret_key:
            raise ValueError("Paystack secret key is required")
        self._secret_key = secret_key
        self._client = client

    async def _request(self, method: str, path: str, *, payload: dict | None = None) -> dict:
        async def send(client: httpx.AsyncClient):
            return await client.request(method, path, headers={"Authorization": f"Bearer {self._secret_key}"}, json=payload)

        try:
            if self._client is None:
                async with httpx.AsyncClient(base_url="https://api.paystack.co", timeout=10.0) as client:
                    response = await send(client)
            else:
                response = await send(self._client)
            response.raise_for_status()
            body = response.json()
        except (httpx.HTTPError, ValueError) as exc:
            raise ProviderUnavailableError("Payment provider is unavailable") from exc
        if not isinstance(body, dict) or body.get("status") is not True or not isinstance(body.get("data"), dict):
            raise ProviderUnavailableError("Payment provider response is invalid")
        return body["data"]

    async def initialize(self, reference: str, email: str, amount_kobo: int, currency: str) -> InitializationResult:
        if amount_kobo <= 0 or currency != "NGN":
            raise ValueError("Invalid payment initialization")
        data = await self._request("POST", "/transaction/initialize", payload={"email": email, "amount": amount_kobo, "currency": currency, "reference": reference})
        if data.get("reference") != reference or not isinstance(data.get("authorization_url"), str) or not data["authorization_url"].startswith("https://checkout.paystack.com/"):
            raise ProviderUnavailableError("Payment provider returned an invalid checkout")
        return InitializationResult(reference, data["authorization_url"], data.get("access_code"))

    async def verify(self, reference: str) -> VerificationResult:
        data = await self._request("GET", f"/transaction/verify/{reference}")
        amount = data.get("amount")
        if data.get("reference") != reference or not isinstance(amount, int) or isinstance(amount, bool) or amount < 0:
            raise ProviderUnavailableError("Payment provider returned invalid verification data")
        paid_at = data.get("paid_at")
        if paid_at:
            try:
                paid_at = datetime.fromisoformat(paid_at)
                if paid_at.utcoffset() is None:
                    raise ValueError("Provider payment time has no timezone")
            except (TypeError, ValueError) as exc:
                raise ProviderUnavailableError("Payment provider returned invalid payment time") from exc
        return VerificationResult(
            reference=reference, status=str(data.get("status")), amount_kobo=amount,
            currency=data.get("currency"), transaction_id=str(data["id"]) if data.get("id") is not None else None,
            channel=data.get("channel"), paid_at=paid_at,
        )


def select_payment_provider(config) -> PaymentProvider:
    if config.app_env == "production" and config.payment_provider != "paystack":
        raise RuntimeError("Production requires explicit Paystack payment provider selection")
    if config.payment_provider == "mock":
        return MockPaymentProvider()
    if not config.paystack_secret_key:
        raise RuntimeError("PAYSTACK_SECRET_KEY is required")
    if config.app_env == "production" and not config.paystack_webhook_secrets and not config.paystack_allow_legacy_signature:
        raise RuntimeError("Paystack webhook verification must be configured")
    return PaystackPaymentProvider(config.paystack_secret_key)
