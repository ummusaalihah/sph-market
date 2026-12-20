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
    fee_kobo: int | None = None
    requested_kobo: int | None = None


@dataclass(frozen=True)
class RefundResult:
    reference: str
    status: str
    amount_kobo: int | None
    currency: str | None
    provider_refund_id: str | None
    transaction_reference: str | None
    transaction_id: str | None = None


class PaymentProvider(Protocol):
    name: str

    async def initialize(
        self, reference: str, email: str, amount_kobo: int, currency: str
    ) -> InitializationResult: ...
    async def verify(self, reference: str) -> VerificationResult: ...
    async def initiate_refund(
        self, reference: str, transaction_reference: str, amount_kobo: int
    ) -> RefundResult: ...
    async def verify_refund(self, reference: str) -> RefundResult: ...


class MockPaymentProvider:
    """A deterministic local provider; success requires an explicit test result."""

    name = "mock"

    def __init__(self) -> None:
        self._results: dict[str, VerificationResult] = {}
        self._refunds: dict[str, RefundResult] = {}

    async def initialize(
        self, reference: str, email: str, amount_kobo: int, currency: str
    ) -> InitializationResult:
        if amount_kobo <= 0 or currency != "NGN":
            raise ValueError("Invalid mock payment")
        self._results.setdefault(
            reference, VerificationResult(reference, "pending", None, currency, None)
        )
        return InitializationResult(reference, f"mock://checkout/{reference}")

    async def verify(self, reference: str) -> VerificationResult:
        return self._results.get(
            reference, VerificationResult(reference, "unknown", None, None, None)
        )

    def set_verification(self, reference: str, result: VerificationResult) -> None:
        if result.reference != reference:
            raise ValueError("Verification reference mismatch")
        self._results[reference] = result

    async def initiate_refund(
        self, reference: str, transaction_reference: str, amount_kobo: int
    ) -> RefundResult:
        if amount_kobo <= 0 or not transaction_reference:
            raise ValueError("Invalid mock refund")
        result = RefundResult(
            reference, "pending", amount_kobo, "NGN", reference, transaction_reference
        )
        existing = self._refunds.setdefault(reference, result)
        if (
            existing.amount_kobo != amount_kobo
            or existing.transaction_reference != transaction_reference
        ):
            raise ValueError("Refund reference was used with different terms")
        return existing

    async def verify_refund(self, reference: str) -> RefundResult:
        return self._refunds.get(
            reference, RefundResult(reference, "unknown", None, None, None, None)
        )

    def set_refund_verification(self, reference: str, result: RefundResult) -> None:
        if result.reference != reference:
            raise ValueError("Refund reference mismatch")
        self._refunds[reference] = result


class PaystackPaymentProvider:
    name = "paystack"

    def __init__(
        self,
        secret_key: str,
        client: httpx.AsyncClient | None = None,
        callback_url: str | None = None,
    ) -> None:
        if not secret_key:
            raise ValueError("Paystack secret key is required")
        self._secret_key = secret_key
        self._client = client
        self._callback_url = callback_url

    async def _request(
        self, method: str, path: str, *, payload: dict | None = None
    ) -> dict:
        async def send(client: httpx.AsyncClient):
            return await client.request(
                method,
                path,
                headers={"Authorization": f"Bearer {self._secret_key}"},
                json=payload,
            )

        try:
            if self._client is None:
                async with httpx.AsyncClient(
                    base_url="https://api.paystack.co", timeout=10.0
                ) as client:
                    response = await send(client)
            else:
                response = await send(self._client)
            response.raise_for_status()
            body = response.json()
        except (httpx.HTTPError, ValueError) as exc:
            raise ProviderUnavailableError("Payment provider is unavailable") from exc
        if (
            not isinstance(body, dict)
            or body.get("status") is not True
            or not isinstance(body.get("data"), dict)
        ):
            raise ProviderUnavailableError("Payment provider response is invalid")
        return body["data"]

    async def initialize(
        self, reference: str, email: str, amount_kobo: int, currency: str
    ) -> InitializationResult:
        if amount_kobo <= 0 or currency != "NGN":
            raise ValueError("Invalid payment initialization")
        payload = {
            "email": email,
            "amount": amount_kobo,
            "currency": currency,
            "reference": reference,
        }
        if self._callback_url:
            payload["callback_url"] = self._callback_url
        data = await self._request("POST", "/transaction/initialize", payload=payload)
        if (
            data.get("reference") != reference
            or not isinstance(data.get("authorization_url"), str)
            or not data["authorization_url"].startswith(
                "https://checkout.paystack.com/"
            )
        ):
            raise ProviderUnavailableError(
                "Payment provider returned an invalid checkout"
            )
        return InitializationResult(
            reference, data["authorization_url"], data.get("access_code")
        )

    async def verify(self, reference: str) -> VerificationResult:
        data = await self._request("GET", f"/transaction/verify/{reference}")
        amount = data.get("amount")
        if (
            data.get("reference") != reference
            or not isinstance(amount, int)
            or isinstance(amount, bool)
            or amount < 0
        ):
            raise ProviderUnavailableError(
                "Payment provider returned invalid verification data"
            )
        paid_at = data.get("paid_at")
        if paid_at:
            try:
                paid_at = datetime.fromisoformat(paid_at)
                if paid_at.utcoffset() is None:
                    raise ValueError("Provider payment time has no timezone")
            except (TypeError, ValueError) as exc:
                raise ProviderUnavailableError(
                    "Payment provider returned invalid payment time"
                ) from exc
        return VerificationResult(
            reference=reference,
            status=str(data.get("status")),
            amount_kobo=amount,
            currency=data.get("currency"),
            transaction_id=str(data["id"]) if data.get("id") is not None else None,
            channel=data.get("channel"),
            paid_at=paid_at,
            requested_kobo=data.get("requested_amount")
            if type(data.get("requested_amount")) is int and not data.get("fees_split")
            else None,
            fee_kobo=data.get("fees")
            if type(data.get("fees")) is int and 0 <= data["fees"] <= amount
            else None,
        )

    @staticmethod
    def _refund_result(data: dict, reference: str) -> RefundResult:
        amount = data.get("amount")
        transaction = data.get("transaction")
        transaction_reference = (
            transaction.get("reference")
            if isinstance(transaction, dict)
            else data.get("transaction_reference")
        )
        if (
            data.get("reference") != reference
            or not isinstance(amount, int)
            or isinstance(amount, bool)
            or amount <= 0
        ):
            raise ProviderUnavailableError(
                "Payment provider returned invalid refund data"
            )
        transaction_id = (
            str(transaction)
            if isinstance(transaction, int) and not isinstance(transaction, bool)
            else (
                str(transaction["id"])
                if isinstance(transaction, dict) and transaction.get("id") is not None
                else None
            )
        )
        return RefundResult(
            reference,
            str(data.get("status")),
            amount,
            data.get("currency"),
            str(data["id"]) if data.get("id") is not None else None,
            transaction_reference,
            transaction_id,
        )

    async def initiate_refund(
        self, reference: str, transaction_reference: str, amount_kobo: int
    ) -> RefundResult:
        if amount_kobo <= 0 or not transaction_reference:
            raise ValueError("Invalid refund initiation")
        data = await self._request(
            "POST",
            "/refund",
            payload={
                "transaction": transaction_reference,
                "amount": amount_kobo,
                "reference": reference,
            },
        )
        return self._refund_result(data, reference)

    async def verify_refund(self, reference: str) -> RefundResult:
        async def send(client: httpx.AsyncClient):
            return await client.get(
                "/refund",
                params={"reference": reference},
                headers={"Authorization": f"Bearer {self._secret_key}"},
            )

        try:
            if self._client is None:
                async with httpx.AsyncClient(
                    base_url="https://api.paystack.co", timeout=10.0
                ) as client:
                    response = await send(client)
            else:
                response = await send(self._client)
            response.raise_for_status()
            body = response.json()
        except (httpx.HTTPError, ValueError) as exc:
            raise ProviderUnavailableError("Payment provider is unavailable") from exc
        if (
            not isinstance(body, dict)
            or body.get("status") is not True
            or not isinstance(body.get("data"), list)
        ):
            raise ProviderUnavailableError("Payment provider response is invalid")
        matches = [
            item
            for item in body["data"]
            if isinstance(item, dict) and item.get("reference") == reference
        ]
        if not matches:
            return RefundResult(reference, "unknown", None, None, None, None)
        if len(matches) != 1:
            raise ProviderUnavailableError(
                "Payment provider returned ambiguous refund data"
            )
        return self._refund_result(matches[0], reference)


def select_payment_provider(config) -> PaymentProvider:
    if config.app_env == "production" and config.payment_provider != "paystack":
        raise RuntimeError(
            "Production requires explicit Paystack payment provider selection"
        )
    if config.payment_provider == "mock":
        return MockPaymentProvider()
    if not config.paystack_secret_key:
        raise RuntimeError("PAYSTACK_SECRET_KEY is required")
    if config.app_env == "production" and not config.paystack_callback_url.startswith(
        "https://"
    ):
        raise RuntimeError("Production requires an HTTPS Paystack callback URL")
    if (
        config.app_env == "production"
        and not config.paystack_webhook_secrets
        and not config.paystack_allow_legacy_signature
    ):
        raise RuntimeError("Paystack webhook verification must be configured")
    return PaystackPaymentProvider(
        config.paystack_secret_key, callback_url=config.paystack_callback_url
    )
