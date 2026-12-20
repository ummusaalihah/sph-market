"""Approved providers are injected by the deployment. No request supplies an endpoint."""

import asyncio
import json
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Protocol

import httpx
from sqlalchemy import or_, select, update

from app.core.config import Settings, settings
from app.core.logging import unexpected_context
from app.modules.pricing.models import CurrencySettings
from app.modules.pricing.service import set_manual_rate
from app.modules.settings.models import BusinessSettings


@dataclass(frozen=True)
class Observation:
    base: str
    quote: str
    rate: Decimal
    observed_at: datetime
    next_update: datetime | None = None


class Provider(Protocol):
    name: str
    currencies: frozenset[str]

    async def observe(self, code: str) -> Observation: ...


class ExchangeRateAPI:
    name = "ExchangeRate-API"
    # https://www.exchangerate-api.com/docs/supported-currencies (NGN is always unity)
    # fmt: off
    currencies = frozenset([
        "AED", "AFN", "ALL", "AMD", "ANG", "AOA", "ARS", "AUD", "AWG", "AZN", "BAM", "BBD", "BDT", "BGN", "BHD", "BIF", "BMD", "BND",
        "BOB", "BRL", "BSD", "BTN", "BWP", "BYN", "BZD", "CAD", "CDF", "CHF", "CLF", "CLP", "CNH", "CNY", "COP", "CRC", "CUP", "CVE",
        "CZK", "DJF", "DKK", "DOP", "DZD", "EGP", "ERN", "ETB", "EUR", "FJD", "FKP", "FOK", "GBP", "GEL", "GGP", "GHS", "GIP", "GMD",
        "GNF", "GTQ", "GYD", "HKD", "HNL", "HRK", "HTG", "HUF", "IDR", "ILS", "IMP", "INR", "IQD", "ISK", "JEP", "JMD", "JOD", "JPY",
        "KES", "KGS", "KHR", "KID", "KMF", "KRW", "KWD", "KYD", "KZT", "LAK", "LBP", "LKR", "LRD", "LSL", "LYD", "MAD", "MDL", "MGA",
        "MKD", "MMK", "MNT", "MOP", "MRU", "MUR", "MVR", "MWK", "MXN", "MYR", "MZN", "NAD", "NIO", "NOK", "NPR", "NZD", "OMR", "PAB",
        "PEN", "PGK", "PHP", "PKR", "PLN", "PYG", "QAR", "RON", "RSD", "RUB", "RWF", "SAR", "SBD", "SCR", "SDG", "SEK", "SGD", "SHP",
        "SLE", "SOS", "SRD", "SSP", "STN", "SYP", "SZL", "THB", "TJS", "TMT", "TND", "TOP", "TRY", "TTD", "TVD", "TWD", "TZS", "UAH",
        "UGX", "USD", "UYU", "UZS", "VES", "VND", "VUV", "WST", "XAF", "XCD", "XDR", "XOF", "XPF", "YER", "ZAR", "ZMW", "ZWL",
    ])
    # fmt: on

    def __init__(self, transport: httpx.AsyncBaseTransport | None = None):
        self.transport = transport

    async def observe(self, code: str) -> Observation:
        if code not in self.currencies:
            raise ValueError("Unsupported currency")
        async with httpx.AsyncClient(
            transport=self.transport, timeout=6, follow_redirects=False, trust_env=False
        ) as client:
            response = await client.get("https://open.er-api.com/v6/latest/" + code)
            response.raise_for_status()
        data = json.loads(response.content, parse_float=Decimal)
        if (
            not isinstance(data, dict)
            or data.get("result") != "success"
            or data.get("base_code") != code
        ):
            raise ValueError("Unexpected exchange rate response")
        rates = data.get("rates")
        rate = rates.get("NGN") if isinstance(rates, dict) else None
        stamp = data.get("time_last_update_unix")
        following = data.get("time_next_update_unix")
        if (
            type(rate) not in (Decimal, int)
            or type(stamp) is not int
            or type(following) is not int
            or not 0 < stamp < following
        ):
            raise ValueError("Invalid NGN quote or timestamp")
        return Observation(
            code,
            "NGN",
            Decimal(rate),
            datetime.fromtimestamp(stamp, UTC),
            datetime.fromtimestamp(following, UTC),
        )


def configured_provider(config: Settings = settings) -> Provider | None:
    return ExchangeRateAPI() if config.fx_provider == "exchangerate_api" else None


class StaleRateError(ValueError):
    """A genuine provider observation which cannot be applied."""


def validate(value: Observation, code: str, max_age: int):
    now = datetime.now(UTC)
    if value.base != code or code == "NGN" or value.quote != "NGN":
        raise ValueError("Wrong currency pair")
    if (
        not isinstance(value.rate, Decimal)
        or not value.rate.is_finite()
        or not 0 < value.rate < 10**12
        or value.rate.as_tuple().exponent < -8
    ):
        raise ValueError("Invalid provider rate")
    if value.observed_at.utcoffset() is None or value.observed_at > now:
        raise ValueError("Invalid observation time")
    if value.observed_at < now - timedelta(minutes=max_age):
        raise StaleRateError(
            "Provider rate is stale. Use a manual rate or wait for the next daily update."
        )
    return value


async def refresh(
    session, provider, code, *, actor=None, test=False, schedule=False, activate=False
):
    code = code.upper()
    if not provider or code not in provider.currencies:
        raise LookupError("No approved provider configured for this pair")
    row = await session.scalar(
        select(CurrencySettings)
        .where(CurrencySettings.currency_code == code)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    now = datetime.now(UTC)
    if not test and not activate and (not row or row.update_mode != "automatic"):
        raise ValueError("Switch to automatic mode explicitly")
    if schedule and row and row.next_refresh_at and row.next_refresh_at > now:
        await session.rollback()
        return None
    config = await session.get(BusinessSettings, 1)
    age = config.rate_max_age_minutes
    revision = row.revision if row else 0
    failures = min(8, row.failures + 1) if row else 1
    if not test and row and row.update_mode == "automatic":
        row.next_refresh_at = now + timedelta(minutes=2)
    await session.commit()
    try:
        observation = await asyncio.wait_for(provider.observe(code), timeout=8)
        stale = False
        try:
            validate(observation, code, age)
        except StaleRateError:
            if not test:
                raise
            stale = True
        if test:
            return {
                "rate": str(observation.rate),
                "observed_at": observation.observed_at,
                "source": provider.name,
                "stale": stale,
                "max_age_minutes": age,
                "next_update": observation.next_update,
            }
        current = await set_manual_rate(
            session,
            code,
            observation.rate,
            provider.name,
            actor,
            observed_at=observation.observed_at,
            expected_revision=revision,
            next_update=observation.next_update,
        )
        return {"rate": str(current.rate), "source": provider.name}
    except Exception as exc:
        await session.rollback()
        limited = (
            isinstance(exc, httpx.HTTPStatusError) and exc.response.status_code == 429
        )
        if not test and revision and not activate:
            message = (
                "Refresh failed. Check provider, pair, freshness and pricing inputs."
            )
            retry = now + timedelta(minutes=min(60, 2**failures))
            if limited:
                retry = now + timedelta(minutes=20)
                message = "Provider request limit reached. Retry after 20 minutes."
            if isinstance(exc, StaleRateError):
                message = (
                    f"Rate exceeds {age} minutes. Await the next feed or edit manually."
                )
                if (
                    observation.next_update
                    and now < observation.next_update <= now + timedelta(hours=26)
                ):
                    retry = observation.next_update
            await session.execute(
                update(CurrencySettings)
                .where(
                    CurrencySettings.currency_code == code,
                    CurrencySettings.revision == revision,
                )
                .values(
                    failures=failures,
                    last_error=message,
                    next_refresh_at=retry,
                )
            )
            await session.commit()
        if isinstance(exc, StaleRateError):
            raise
        if limited:
            raise ValueError(
                "Provider request limit reached. Retry after 20 minutes."
            ) from exc
        raise ValueError(
            "Refresh failed or rate changed. Check provider and reload the currency."
        ) from exc


async def scheduled_refresh(session, provider):
    if not provider:
        return 0
    code = await session.scalar(
        select(CurrencySettings.currency_code)
        .where(
            CurrencySettings.update_mode == "automatic",
            CurrencySettings.currency_code.in_(provider.currencies),
            or_(
                CurrencySettings.next_refresh_at.is_(None),
                CurrencySettings.next_refresh_at <= datetime.now(UTC),
            ),
        )
        .order_by(CurrencySettings.next_refresh_at.asc().nullsfirst())
        .limit(1)
        .with_for_update(skip_locked=True)
    )
    if not code:
        return 0
    try:
        await refresh(session, provider, code, schedule=True)
    except ValueError as exc:
        session.info["worker_error"] = unexpected_context(None, exc.__cause__ or exc)
        await session.rollback()
    return 1
