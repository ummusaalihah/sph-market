import json
from datetime import UTC, datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal
from hashlib import sha256
from uuid import UUID

from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.audit.service import record_audit
from app.modules.offers.models import PurchaseOffer
from app.modules.offers.service import get_offer
from app.modules.pricing.models import CurrencySettings, ExchangeRate
from app.modules.settings.models import BusinessSettings


def calculate_dynamic_price(
    supplier_price: Decimal,
    rate: Decimal,
    buffer_percentage: Decimal,
    expenses: Decimal,
    markup_percentage: Decimal,
) -> Decimal:
    values = (supplier_price, rate, buffer_percentage, expenses, markup_percentage)
    if any(not value.is_finite() or value < 0 for value in values) or rate == 0:
        raise ValueError("Invalid pricing input")
    cost = supplier_price * rate * (1 + buffer_percentage / 100) + expenses
    return (cost * (1 + markup_percentage / 100)).quantize(
        Decimal("0.01"), rounding=ROUND_HALF_UP
    )


async def set_manual_rate(
    session: AsyncSession,
    currency: str,
    rate: Decimal,
    source: str,
    actor_id: UUID | None,
    *,
    observed_at: datetime | None = None,
    expected_revision: int | None = None,
    next_update: datetime | None = None,
) -> ExchangeRate:
    if (
        len(currency) != 3
        or not currency.isascii()
        or not currency.isalpha()
        or currency.upper() == "NGN"
        or not source.strip()
        or len(source) > 100
        or not rate.is_finite()
        or rate <= 0
    ):
        raise ValueError("Invalid exchange rate")
    currency = currency.upper()
    await session.execute(
        text("SELECT pg_advisory_xact_lock(hashtextextended(:code, 0))"),
        {"code": f"fx:{currency}"},
    )
    setting = await session.scalar(
        select(CurrencySettings)
        .where(CurrencySettings.currency_code == currency)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if expected_revision is not None and (
        (setting.revision if setting else 0) != expected_revision
    ):
        raise ValueError("Currency changed during refresh")
    if setting is None:
        setting = CurrencySettings(
            currency_code=currency, update_mode="manual", updated_by=actor_id
        )
        session.add(setting)
        await session.flush()
    previous = await session.scalar(
        select(ExchangeRate)
        .where(
            ExchangeRate.base_currency == currency,
            ExchangeRate.quote_currency == "NGN",
            ExchangeRate.is_active.is_(True),
        )
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if (
        previous
        and observed_at
        and previous.source_type == "automatic"
        and observed_at < previous.effective_at
    ):
        raise ValueError("Rate observation predates the active rate")
    config = await session.get(BusinessSettings, 1)
    now = datetime.now(UTC)
    scheduled = now + timedelta(minutes=config.rate_refresh_interval_minutes)
    if next_update and now < next_update <= now + timedelta(hours=26):
        scheduled = max(scheduled, next_update)
    if observed_at and observed_at < now - timedelta(
        minutes=config.rate_max_age_minutes
    ):
        raise ValueError("Automatic rate expired during refresh")
    if (
        previous
        and observed_at
        and setting.update_mode == "automatic"
        and previous.source_type == "automatic"
        and previous.source == source
        and previous.effective_at == observed_at
        and previous.rate == rate
    ):
        setting.next_refresh_at = scheduled
        setting.last_success_at = now
        setting.failures = 0
        setting.last_error = None
        await session.commit()
        return previous
    if previous:
        previous.is_active = False
        await session.flush()
    mode = "automatic" if observed_at else "manual"
    setting.update_mode = mode
    setting.revision += 1
    setting.failures = 0
    setting.last_error = None
    setting.next_refresh_at = None
    setting.updated_by = actor_id
    current = ExchangeRate(
        base_currency=currency,
        quote_currency="NGN",
        rate=rate,
        source=source,
        source_type=mode,
        is_active=True,
        effective_at=observed_at or datetime.now(UTC),
        created_by=actor_id,
    )
    session.add(current)
    await session.flush()
    if observed_at:
        setting.next_refresh_at = scheduled
        setting.last_success_at = datetime.now(UTC)
    affected = (
        await session.scalars(
            select(PurchaseOffer)
            .where(
                PurchaseOffer.deleted_at.is_(None),
                PurchaseOffer.pricing_mode == "dynamic",
                PurchaseOffer.supplier_currency == currency,
                PurchaseOffer.supplier_price.is_not(None),
            )
            .with_for_update()
        )
    ).all()
    for offer in affected:
        snapshot = await price_snapshot(session, offer, {})
        old_price = str(offer.selling_price)
        if config.price_update_mode == "automatic":
            _publish(offer, snapshot["inputs"])
            action = "pricing.publish"
        else:
            offer.pending_price = Decimal(snapshot["inputs"]["selling_price"])
            offer.pending_exchange_rate_id = current.id
            offer.pending_pricing_snapshot = snapshot
            action = "pricing.propose"
        await record_audit(
            session,
            actor_type="user" if actor_id else "system",
            actor_id=actor_id,
            action=action,
            entity_type="purchase_offers",
            entity_id=str(offer.id),
            old_values={"selling_price": old_price},
            new_values=snapshot,
        )
    await record_audit(
        session,
        actor_type="user" if actor_id else "system",
        actor_id=actor_id,
        action="exchange_rates." + mode,
        entity_type="exchange_rates",
        entity_id=str(current.id),
        old_values={"rate": str(previous.rate)} if previous else None,
        new_values={
            "rate": str(rate),
            "source": source,
            "base_currency": currency,
            "update_mode": mode,
            "revision": setting.revision,
        },
    )
    await session.commit()
    return current


async def price_snapshot(
    session: AsyncSession, offer: PurchaseOffer, proposed: dict, *, lock: bool = False
) -> dict:
    settings_query = select(BusinessSettings).where(BusinessSettings.id == 1)
    if lock:
        settings_query = settings_query.with_for_update().execution_options(
            populate_existing=True
        )
    settings = await session.scalar(settings_query)
    if settings is None:
        raise ValueError("Business settings missing")
    mode = proposed.get("pricing_mode", offer.pricing_mode)
    shipping = Decimal(str(proposed.get("shipping_fee", offer.shipping_fee)))
    if not shipping.is_finite() or shipping < 0:
        raise ValueError("Invalid shipping fee")
    if offer.purchase_type == "in_stock" and shipping != 0:
        raise ValueError("In-stock offers cannot include a separate shipping fee.")
    values = {
        "pricing_mode": mode,
        "shipping_fee": str(shipping),
        "offer_id": str(offer.id),
        "variant_id": str(offer.variant_id),
        "purchase_type": offer.purchase_type,
        "price_update_mode": settings.price_update_mode,
        "buffer_percentage": str(settings.exchange_rate_buffer_percentage),
        "default_markup_percentage": str(settings.default_markup_percentage),
        "rate_max_age_minutes": settings.rate_max_age_minutes,
    }
    if mode == "fixed":
        price = Decimal(str(proposed.get("selling_price", offer.selling_price)))
        if price <= 0 or not price.is_finite():
            raise ValueError("Fixed selling price must be positive")
        values.update(
            {
                "selling_price": str(
                    price.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
                ),
                "exchange_rate_id": None,
            }
        )
    elif mode == "dynamic":
        if proposed.get("supplier_price", offer.supplier_price) is None:
            raise ValueError("Supplier price is required for dynamic pricing")
        supplier_price = Decimal(
            str(proposed.get("supplier_price", offer.supplier_price))
        )
        currency = proposed.get("supplier_currency", offer.supplier_currency)
        expenses = Decimal(
            str(proposed.get("estimated_expenses", offer.estimated_expenses))
        )
        markup = Decimal(
            str(
                proposed.get(
                    "markup_percentage",
                    offer.markup_percentage
                    if offer.markup_percentage is not None
                    else settings.default_markup_percentage,
                )
            )
        )
        if not currency or len(currency) != 3 or not currency.isalpha() or expenses < 0:
            raise ValueError("Invalid dynamic pricing inputs")
        currency = currency.upper()
        rate_query = select(ExchangeRate).where(
            ExchangeRate.base_currency == currency, ExchangeRate.is_active.is_(True)
        )
        currency_query = select(CurrencySettings).where(
            CurrencySettings.currency_code == currency
        )
        if lock:
            currency_query = currency_query.with_for_update().execution_options(
                populate_existing=True
            )
            rate_query = rate_query.with_for_update().execution_options(
                populate_existing=True
            )
        currency_setting = await session.scalar(currency_query)
        rate = await session.scalar(rate_query)
        if currency == "NGN":
            rate = ExchangeRate(
                rate=Decimal(1), source="NGN unity", source_type="manual"
            )
            currency_setting = CurrencySettings(
                currency_code="NGN", update_mode="manual"
            )
            values["buffer_percentage"] = "0"
        if rate is None or currency_setting is None:
            raise ValueError("No active exchange rate")
        if currency_setting.update_mode == "automatic":
            age = (datetime.now(UTC) - rate.effective_at).total_seconds() / 60
            if rate.source_type != "automatic" or age > settings.rate_max_age_minutes:
                raise ValueError("Automatic exchange rate is stale")
        price = calculate_dynamic_price(
            supplier_price,
            rate.rate,
            Decimal(values["buffer_percentage"]),
            expenses,
            markup,
        )
        values.update(
            {
                "selling_price": str(price),
                "supplier_price": str(supplier_price),
                "supplier_currency": currency,
                "estimated_expenses": str(expenses),
                "markup_percentage": str(markup),
                "exchange_rate_id": str(rate.id) if rate.id else None,
                "exchange_rate": str(rate.rate),
                "exchange_rate_effective_at": rate.effective_at.isoformat()
                if rate.effective_at
                else None,
                "exchange_rate_mode": currency_setting.update_mode,
                "exchange_rate_source": rate.source,
            }
        )
    else:
        raise ValueError("Invalid pricing mode")
    if (
        not Decimal("0.01")
        <= Decimal(values["selling_price"])
        <= Decimal("999999999999.99")
    ):
        raise ValueError("Selling price is outside the supported range")
    serialized = json.dumps(
        values, sort_keys=True, separators=(",", ":"), ensure_ascii=False
    )
    return {"inputs": values, "fingerprint": sha256(serialized.encode()).hexdigest()}


async def update_offer_price(
    session: AsyncSession, identifier: UUID, proposed: dict, actor_id: UUID
) -> PurchaseOffer:
    offer = await get_offer(session, identifier, lock=True)
    await stage_price(session, offer, proposed, actor_id)
    await session.commit()
    return offer


async def stage_price(session, offer, proposed, actor_id, *, review=False):
    identifier = offer.id
    expected = proposed.get("expected_fingerprint")
    snapshot = await price_snapshot(session, offer, proposed, lock=True)
    if expected and expected != snapshot["fingerprint"]:
        raise ValueError("Pricing inputs changed; recalculate proposal")
    inputs = snapshot["inputs"]
    settings = await session.get(BusinessSettings, 1)
    old = {
        "selling_price": str(offer.selling_price),
        "exchange_rate_id": str(offer.exchange_rate_id)
        if offer.exchange_rate_id
        else None,
    }
    if review or settings.price_update_mode == "approval":
        offer.pending_price = Decimal(inputs["selling_price"])
        offer.pending_exchange_rate_id = (
            UUID(inputs["exchange_rate_id"]) if inputs["exchange_rate_id"] else None
        )
        offer.pending_pricing_snapshot = snapshot
        action = "pricing.propose"
    else:
        _publish(offer, inputs)
        action = "pricing.publish"
    await record_audit(
        session,
        actor_type="user",
        actor_id=actor_id,
        action=action,
        entity_type="purchase_offers",
        entity_id=str(identifier),
        old_values=old,
        new_values=snapshot,
    )


def _publish(offer: PurchaseOffer, inputs: dict):
    offer.pricing_mode = inputs["pricing_mode"]
    offer.selling_price = Decimal(inputs["selling_price"])
    offer.shipping_fee = Decimal(inputs["shipping_fee"])
    offer.exchange_rate_id = (
        UUID(inputs["exchange_rate_id"]) if inputs["exchange_rate_id"] else None
    )
    if offer.pricing_mode == "dynamic":
        offer.supplier_price = Decimal(inputs["supplier_price"])
        offer.supplier_currency = inputs["supplier_currency"]
        offer.estimated_expenses = Decimal(inputs["estimated_expenses"])
        offer.markup_percentage = Decimal(inputs["markup_percentage"])
    offer.pending_price = None
    offer.pending_exchange_rate_id = None
    offer.pending_pricing_snapshot = None
    offer.price_updated_at = datetime.now(UTC)


async def approve_offer_price(
    session: AsyncSession, identifier: UUID, fingerprint: str, actor_id: UUID
) -> PurchaseOffer:
    offer = await get_offer(session, identifier, lock=True)
    if (
        not offer.pending_pricing_snapshot
        or offer.pending_pricing_snapshot["fingerprint"] != fingerprint
    ):
        raise ValueError("Pending proposal changed")
    prior = offer.pending_pricing_snapshot["inputs"]
    current = await price_snapshot(session, offer, prior, lock=True)
    if current["fingerprint"] != fingerprint:
        raise ValueError("Pricing inputs changed; recalculate proposal")
    old = {
        "selling_price": str(offer.selling_price),
        "exchange_rate_id": str(offer.exchange_rate_id)
        if offer.exchange_rate_id
        else None,
    }
    _publish(offer, current["inputs"])
    await record_audit(
        session,
        actor_type="user",
        actor_id=actor_id,
        action="pricing.approve",
        entity_type="purchase_offers",
        entity_id=str(identifier),
        old_values=old,
        new_values=current,
    )
    await session.commit()
    return offer


async def set_currency_mode(
    session: AsyncSession, code: str, mode: str, actor_id: UUID
) -> CurrencySettings:
    code = code.upper()
    if len(code) != 3 or not code.isalpha() or mode not in ("manual", "automatic"):
        raise ValueError("Invalid currency or mode")
    setting = await session.scalar(
        select(CurrencySettings)
        .where(CurrencySettings.currency_code == code)
        .with_for_update()
    )
    if setting is None:
        raise ValueError("Currency not configured")
    if mode == "automatic":
        rate = await session.scalar(
            select(ExchangeRate).where(
                ExchangeRate.base_currency == code, ExchangeRate.is_active.is_(True)
            )
        )
        config = await session.get(BusinessSettings, 1)
        if (
            rate is None
            or rate.source_type != "automatic"
            or (datetime.now(UTC) - rate.effective_at).total_seconds() / 60
            > config.rate_max_age_minutes
        ):
            raise ValueError("Fresh validated automatic rate required")
    old = setting.update_mode
    setting.update_mode = mode
    setting.revision += 1
    setting.next_refresh_at = datetime.now(UTC) if mode == "automatic" else None
    setting.updated_by = actor_id
    await record_audit(
        session,
        actor_type="user",
        actor_id=actor_id,
        action="currencies.mode",
        entity_type="currency_settings",
        entity_id=code,
        old_values={"update_mode": old},
        new_values={"update_mode": mode},
    )
    await session.commit()
    return setting


async def reject_offer_price(
    session: AsyncSession, identifier: UUID, reason: str, actor_id: UUID
) -> PurchaseOffer:
    offer = await get_offer(session, identifier, lock=True)
    if offer.pending_pricing_snapshot is None or not reason.strip():
        raise ValueError("No pending price or reason")
    previous = offer.pending_pricing_snapshot
    offer.pending_price = None
    offer.pending_exchange_rate_id = None
    offer.pending_pricing_snapshot = None
    await record_audit(
        session,
        actor_type="user",
        actor_id=actor_id,
        action="pricing.reject",
        entity_type="purchase_offers",
        entity_id=str(identifier),
        old_values=previous,
        new_values={"reason": reason},
    )
    await session.commit()
    return offer
