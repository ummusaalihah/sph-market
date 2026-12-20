# ruff: noqa: B008
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import get_db
from app.modules.identity.dependencies import require_permission
from app.modules.identity.models import User
from app.modules.offers.models import PurchaseOffer
from app.modules.offers.router import output as offer_output
from app.modules.offers.service import get_offer
from app.modules.pricing.fx import configured_provider, refresh
from app.modules.pricing.models import CurrencySettings, ExchangeRate
from app.modules.pricing.service import (
    approve_offer_price,
    price_snapshot,
    reject_offer_price,
    set_currency_mode,
    set_manual_rate,
    update_offer_price,
)
from app.modules.settings.models import BusinessSettings

router = APIRouter(tags=["pricing"])


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ManualRate(Input):
    base_currency: str = Field(min_length=3, max_length=3)
    rate: Decimal = Field(gt=0, max_digits=20, decimal_places=8)
    source: str = Field(min_length=1, max_length=100)

    @field_validator("rate", mode="before")
    @classmethod
    def require_decimal_string(cls, value):
        if not isinstance(value, str):
            raise ValueError("Rate must be a decimal string")  # noqa: TRY004
        return value


class Mode(Input):
    update_mode: str = Field(pattern="^(manual|automatic)$")


class Price(Input):
    expected_fingerprint: str | None = Field(default=None, pattern="^[a-f0-9]{64}$")
    pricing_mode: str = Field(pattern="^(fixed|dynamic)$")
    selling_price: Decimal | None = Field(
        default=None, gt=0, max_digits=14, decimal_places=2
    )
    supplier_price: Decimal | None = Field(
        default=None, gt=0, max_digits=14, decimal_places=2
    )
    supplier_currency: str | None = Field(default=None, min_length=3, max_length=3)
    estimated_expenses: Decimal = Field(
        default=Decimal(0), ge=0, max_digits=14, decimal_places=2
    )
    markup_percentage: Decimal | None = Field(
        default=None, ge=0, max_digits=7, decimal_places=2
    )
    shipping_fee: Decimal = Field(
        default=Decimal(0), ge=0, max_digits=14, decimal_places=2
    )

    @field_validator(
        "selling_price",
        "supplier_price",
        "estimated_expenses",
        "markup_percentage",
        "shipping_fee",
        mode="before",
    )
    @classmethod
    def require_decimal_string(cls, value):
        if value is not None and not isinstance(value, str):
            raise ValueError("Money must be a decimal string")
        return value


class Approval(Input):
    expected_fingerprint: str = Field(pattern="^[a-f0-9]{64}$")


class Rejection(Input):
    reason: str = Field(min_length=1)


def rate_output(rate):
    return {
        key: str(getattr(rate, key)) if key == "rate" else getattr(rate, key)
        for key in (
            "id",
            "base_currency",
            "quote_currency",
            "rate",
            "source",
            "source_type",
            "is_active",
            "effective_at",
            "created_at",
        )
    }


@router.get("/admin/exchange-rates")
async def rates(
    base_currency: str | None = None,
    is_active: bool | None = None,
    effective_from: AwareDatetime | None = None,
    effective_to: AwareDatetime | None = None,
    limit: int = 20,
    offset: int = 0,
    session: AsyncSession = Depends(get_db),
    user: User = Depends(require_permission("exchange_rates.read")),
):
    if limit < 1 or limit > 100 or offset < 0:
        raise HTTPException(422)
    query = select(ExchangeRate)
    if base_currency:
        query = query.where(ExchangeRate.base_currency == base_currency.upper())
    if is_active is not None:
        query = query.where(ExchangeRate.is_active == is_active)
    if effective_from:
        query = query.where(ExchangeRate.effective_at >= effective_from)
    if effective_to:
        query = query.where(ExchangeRate.effective_at <= effective_to)
    total = await session.scalar(select(func.count()).select_from(query.subquery()))
    rows = (
        await session.scalars(
            query.order_by(ExchangeRate.effective_at.desc(), ExchangeRate.id)
            .limit(limit)
            .offset(offset)
        )
    ).all()
    return {
        "items": [rate_output(rate) for rate in rows],
        "total": total,
        "limit": limit,
        "offset": offset,
    }


@router.post("/admin/exchange-rates/manual", status_code=201)
async def manual_rate(
    payload: ManualRate,
    session: AsyncSession = Depends(get_db),
    user: User = Depends(require_permission("exchange_rates.update")),
):
    try:
        return rate_output(
            await set_manual_rate(
                session, payload.base_currency, payload.rate, payload.source, user.id
            )
        )
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@router.get("/admin/currencies")
async def currencies(
    request: Request,
    session: AsyncSession = Depends(get_db),
    user: User = Depends(require_permission("exchange_rates.read")),
):
    provider = getattr(request.app.state, "fx_provider", None) or configured_provider(
        request.app.state.settings
    )
    settings = await session.get(BusinessSettings, 1)
    count = (
        select(func.count(PurchaseOffer.id))
        .where(
            PurchaseOffer.deleted_at.is_(None),
            PurchaseOffer.pricing_mode == "dynamic",
            PurchaseOffer.supplier_currency == CurrencySettings.currency_code,
        )
        .correlate(CurrencySettings)
        .scalar_subquery()
    )
    result = []
    for row, rate, affected in await session.execute(
        select(CurrencySettings, ExchangeRate, count)
        .outerjoin(
            ExchangeRate,
            (ExchangeRate.base_currency == CurrencySettings.currency_code)
            & ExchangeRate.is_active.is_(True),
        )
        .order_by(CurrencySettings.currency_code)
    ):
        status = (
            "missing"
            if not rate
            else "stale"
            if row.update_mode == "automatic"
            and (
                rate.source_type != "automatic"
                or rate.effective_at
                < datetime.now(UTC) - timedelta(minutes=settings.rate_max_age_minutes)
            )
            else "active"
        )
        result.append(
            {
                "currency_code": row.currency_code,
                "update_mode": row.update_mode,
                "updated_at": row.updated_at,
                "revision": row.revision,
                "max_age_minutes": settings.rate_max_age_minutes,
                "provider": provider.name
                if provider and row.currency_code in provider.currencies
                else None,
                "last_success_at": row.last_success_at,
                "next_refresh_at": row.next_refresh_at,
                "last_error": row.last_error,
                "affected": affected,
                "status": status,
                "rate": str(rate.rate) if rate else None,
                "source": rate.source if rate else None,
                "observed_at": rate.effective_at if rate else None,
            }
        )
    return result


@router.patch("/admin/currencies/{code}/mode")
async def currency_mode(
    code: str,
    payload: Mode,
    session: AsyncSession = Depends(get_db),
    user: User = Depends(require_permission("exchange_rates.update")),
):
    try:
        row = await set_currency_mode(session, code, payload.update_mode, user.id)
        return {"currency_code": row.currency_code, "update_mode": row.update_mode}
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc


@router.post("/admin/currencies/{code}/refresh")
@router.post("/admin/currencies/{code}/test")
async def refresh_currency(
    code: str,
    request: Request,
    activate: bool = False,
    session: AsyncSession = Depends(get_db),
    user: User = Depends(require_permission("exchange_rates.update")),
):
    provider = getattr(request.app.state, "fx_provider", None) or configured_provider(
        request.app.state.settings
    )
    try:
        return await refresh(
            session,
            provider,
            code,
            actor=user.id,
            test=request.url.path.endswith("/test"),
            activate=activate,
        )
    except LookupError as exc:
        raise HTTPException(503, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc


@router.get("/admin/pricing/pending")
async def pending(
    session: AsyncSession = Depends(get_db),
    user: User = Depends(require_permission("pricing.approve")),
):
    return [
        offer_output(offer, True)
        for offer in (
            await session.scalars(
                select(PurchaseOffer).where(
                    PurchaseOffer.deleted_at.is_(None),
                    PurchaseOffer.pending_price.is_not(None),
                )
            )
        ).all()
    ]


@router.post("/admin/offers/{identifier}/price-preview")
async def preview(
    identifier: UUID,
    payload: Price,
    session: AsyncSession = Depends(get_db),
    user: User = Depends(require_permission("pricing.update")),
):
    try:
        snapshot = await price_snapshot(
            session,
            await get_offer(session, identifier),
            payload.model_dump(exclude_none=True),
        )
        inputs = snapshot["inputs"]
        total = Decimal(inputs["selling_price"]) + Decimal(inputs["shipping_fee"])
        breakdown = {"unit_total": f"{total:.2f}"}
        if inputs["pricing_mode"] == "dynamic":
            converted = Decimal(inputs["supplier_price"]) * Decimal(
                inputs["exchange_rate"]
            )
            buffered = converted * (1 + Decimal(inputs["buffer_percentage"]) / 100)
            breakdown.update(
                converted=str(converted),
                landed=str(buffered + Decimal(inputs["estimated_expenses"])),
            )
        return {**snapshot, "breakdown": breakdown}
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@router.patch("/admin/offers/{identifier}/pricing")
async def update_price(
    identifier: UUID,
    payload: Price,
    session: AsyncSession = Depends(get_db),
    user: User = Depends(require_permission("pricing.update")),
):
    try:
        return offer_output(
            await update_offer_price(
                session, identifier, payload.model_dump(exclude_none=True), user.id
            ),
            True,
        )
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@router.post("/admin/offers/{identifier}/pricing/approve")
async def approve_price(
    identifier: UUID,
    payload: Approval,
    session: AsyncSession = Depends(get_db),
    user: User = Depends(require_permission("pricing.approve")),
):
    try:
        return offer_output(
            await approve_offer_price(
                session, identifier, payload.expected_fingerprint, user.id
            ),
            True,
        )
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc


@router.post("/admin/offers/{identifier}/pricing/reject")
async def reject_price(
    identifier: UUID,
    payload: Rejection,
    session: AsyncSession = Depends(get_db),
    user: User = Depends(require_permission("pricing.approve")),
):
    try:
        return offer_output(
            await reject_offer_price(session, identifier, payload.reason, user.id), True
        )
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc
