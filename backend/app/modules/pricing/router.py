# ruff: noqa: B008
from decimal import Decimal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import get_db
from app.modules.catalogue.service import get_required
from app.modules.identity.dependencies import require_permission
from app.modules.identity.models import User
from app.modules.offers.models import PurchaseOffer
from app.modules.offers.router import output as offer_output
from app.modules.pricing.models import CurrencySettings, ExchangeRate
from app.modules.pricing.service import (
    approve_offer_price,
    price_snapshot,
    reject_offer_price,
    set_currency_mode,
    set_manual_rate,
    update_offer_price,
)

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
    session: AsyncSession = Depends(get_db),
    user: User = Depends(require_permission("exchange_rates.read")),
):
    return [
        {
            "currency_code": row.currency_code,
            "update_mode": row.update_mode,
            "updated_at": row.updated_at,
        }
        for row in (
            await session.scalars(
                select(CurrencySettings).order_by(CurrencySettings.currency_code)
            )
        ).all()
    ]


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
async def refresh_currency(
    code: str, user: User = Depends(require_permission("exchange_rates.update"))
):
    raise HTTPException(503, "Automatic FX provider is not configured")


@router.get("/admin/pricing/pending")
async def pending(
    session: AsyncSession = Depends(get_db),
    user: User = Depends(require_permission("pricing.approve")),
):
    return [
        offer_output(offer, True)
        for offer in (
            await session.scalars(
                select(PurchaseOffer).where(PurchaseOffer.pending_price.is_not(None))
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
        return await price_snapshot(
            session,
            await get_required(session, PurchaseOffer, identifier),
            payload.model_dump(exclude_none=True),
        )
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
