# ruff: noqa: B008
from decimal import Decimal
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import select

from app.core.exceptions import ResourceNotFoundError
from app.db.session import get_db
from app.modules.identity.dependencies import require_origin
from app.modules.orders import guest
from app.modules.orders.receipt import ensure_pdf
from app.modules.orders.router import enforce_limit
from app.modules.orders.schemas import OrderRequest
from app.modules.orders.service import create_orders
from app.modules.payments.models import Payment
from app.modules.payments.router import (
    MockOutcome,
    PaymentInitialize,
    guest_initialize,
    guest_mock_outcome,
    provider_for,
)
from app.modules.payments.router import enforce_limit as payment_limit
from app.modules.payments.service import initialize_allocations

COOKIE = "sph_guest"
HEADERS = {"Cache-Control": "private, no-store", "X-Robots-Tag": "noindex, nofollow"}


def guard(request: Request, response: Response):
    require_origin(request)
    if request.headers.get("x-sph-guest") != "1":
        raise HTTPException(403)
    response.headers.update(HEADERS)


router = APIRouter(prefix="/guest", tags=["guest"], dependencies=[Depends(guard)])


async def device(request: Request):
    digest = guest.active(
        request.app.state.settings.jwt_secret, request.cookies.get(COOKIE)
    )
    if not digest:
        raise ResourceNotFoundError()
    return digest


@router.post("/session")
async def start(request: Request, response: Response, session=Depends(get_db)):
    await enforce_limit(request, session, "guest_session")
    token = guest.begin(
        request.app.state.settings.jwt_secret, request.cookies.get(COOKIE)
    )
    response.set_cookie(
        COOKIE,
        token,
        httponly=True,
        secure=request.app.state.settings.app_env == "production"
        or request.url.scheme == "https",
        samesite="lax",
        path="/api/v1/guest",
    )
    return {"active": True}


@router.post("/forget")
async def forget(request: Request, response: Response, session=Depends(get_db)):
    await guest.forget(
        session,
        guest.active(
            request.app.state.settings.jwt_secret, request.cookies.get(COOKIE)
        ),
    )
    response.delete_cookie(COOKIE, path="/api/v1/guest")
    return {"active": False}


@router.post("/checkout", status_code=201)
async def checkout(
    payload: OrderRequest,
    request: Request,
    digest=Depends(device),
    session=Depends(get_db),
):
    return await create_orders(
        session,
        payload,
        request.app.state.settings.jwt_secret,
        guest_digest=digest,
        checkout_config=request.app.state.settings,
    )


class Recovery(BaseModel):
    key: str = Field(min_length=8, max_length=100)


@router.post("/recover")
async def recover(payload: Recovery, digest=Depends(device), session=Depends(get_db)):
    return await guest.recover(session, digest, payload.key)


class History(BaseModel):
    tab: Literal["all", "awaiting", "processing", "completed", "closed"] = "all"
    offset: int = Field(0, ge=0, le=1000000)


@router.post("/orders")
async def orders(
    payload: History, request: Request, digest=Depends(device), session=Depends(get_db)
):
    await enforce_limit(request, session, "guest_history")
    return await guest.history(session, digest, payload.tab, payload.offset)


class Access(BaseModel):
    order_reference: str | None = Field(None, min_length=32, max_length=32)
    phone_number: str | None = Field(None, max_length=32)


class Attempt(Access):
    payment_reference: str = Field(min_length=8, max_length=100)


class Allocation(BaseModel):
    order_reference: str = Field(min_length=32, max_length=32)
    amount: str = Field(pattern=r"^[0-9]{1,12}(\.[0-9]{1,2})?$")


class Pay(PaymentInitialize):
    allocations: list[Allocation] | None = Field(None, min_length=2, max_length=100)
    phone_number: str | None = Field(None, max_length=32)


class Simulation(Attempt):
    outcome: Literal["successful", "failed", "pending"]


async def resolve(payload, request, session):
    digest = guest.active(
        request.app.state.settings.jwt_secret, request.cookies.get(COOKIE)
    )
    if payload.phone_number or not digest:
        await enforce_limit(request, session, "track")
    if not payload.order_reference and not isinstance(payload, Attempt):
        raise ResourceNotFoundError()
    return await guest.authorize(
        session,
        digest,
        payload.order_reference,
        payload.phone_number,
        getattr(payload, "payment_reference", None),
    )


@router.post("/track")
async def track(payload: Access, request: Request, session=Depends(get_db)):
    return await guest.summary(session, await resolve(payload, request, session))


@router.post("/pay", status_code=201)
async def pay(payload: Pay, request: Request, session=Depends(get_db)):
    if payload.allocations is not None:
        digest = await device(request)
        await payment_limit(request, session, "payment_initialize")
        shares = {
            part.order_reference.upper(): Decimal(part.amount)
            for part in payload.allocations
        }
        if (
            payload.phone_number
            or len(shares) != len(payload.allocations)
            or payload.order_reference.upper() not in shares
        ):
            raise HTTPException(422, "Invalid checkout allocation")
        try:
            return await initialize_allocations(
                session,
                shares,
                payload.amount,
                payload.idempotency_key,
                provider_for(request),
                digest=digest,
            )
        except ValueError as exc:
            raise HTTPException(422, "Invalid payment amounts") from exc
    order = await resolve(payload, request, session)
    return await guest_initialize(
        PaymentInitialize(
            **{
                **payload.model_dump(mode="json", exclude={"allocations"}),
                "phone_number": order.customer_phone,
            }
        ),
        request,
        session,
    )


@router.post("/verify")
async def verify(payload: Attempt, request: Request, session=Depends(get_db)):
    await payment_limit(request, session, "payment_verify")
    order = await resolve(payload, request, session)
    return await guest.verify(
        session,
        order,
        payload.payment_reference,
        provider_for(request),
        guest.active(
            request.app.state.settings.jwt_secret, request.cookies.get(COOKIE)
        ),
    )


@router.post("/mock")
async def mock(payload: Simulation, request: Request, session=Depends(get_db)):
    order = await resolve(payload, request, session)
    return await guest_mock_outcome(
        MockOutcome(
            order_reference=order.reference,
            phone_number=order.customer_phone,
            payment_reference=payload.payment_reference,
            outcome=payload.outcome,
        ),
        request,
        session,
    )


@router.post("/receipt")
async def receipt(payload: Attempt, request: Request, session=Depends(get_db)):
    order = await resolve(payload, request, session)
    identifier = await session.scalar(
        select(Payment.id).where(
            Payment.order_id == order.id, Payment.reference == payload.payment_reference
        )
    )
    if not identifier:
        raise ResourceNotFoundError()
    return Response(
        await ensure_pdf(session, identifier, request.app.state.settings, order.id),
        media_type="application/pdf",
        headers={
            **HEADERS,
            "Content-Disposition": 'attachment; filename="SPH-receipt.pdf"',
        },
    )


class Transfer(BaseModel):
    token: str = Field(pattern=r"^[A-Za-z0-9_-]{43}$")


@router.post("/whatsapp/order")
async def whatsapp_order(
    payload: Transfer, request: Request, digest=Depends(device), session=Depends(get_db)
):
    from app.modules.whatsapp.tracking import open_order

    await enforce_limit(request, session, "whatsapp_transfer")
    return await open_order(session, payload.token, digest, request.app.state.settings)


@router.post("/whatsapp")
async def transfer(
    payload: Transfer, request: Request, digest=Depends(device), session=Depends(get_db)
):
    from app.modules.whatsapp.cart import claim

    await enforce_limit(request, session, "whatsapp_transfer")
    return await claim(session, payload.token, digest, request.app.state.settings)


@router.post("/whatsapp/checkout", status_code=201)
async def transferred_checkout(
    payload: OrderRequest,
    transfer: Transfer,
    request: Request,
    digest=Depends(device),
    session=Depends(get_db),
):
    config = request.app.state.settings
    return await create_orders(
        session,
        payload,
        config.jwt_secret,
        guest_digest=digest,
        checkout_config=config,
        handoff=transfer.token,
    )
