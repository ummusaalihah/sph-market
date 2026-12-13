# ruff: noqa: B008
from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import get_db
from app.modules.payments.webhooks import persist_webhook, verify_paystack_signature

router = APIRouter(tags=["webhooks"])


@router.post("/webhooks/paystack")
async def paystack_webhook(request: Request, session: AsyncSession = Depends(get_db)):
    raw = await request.body()
    config = request.app.state.settings
    if not verify_paystack_signature(raw, request.headers.get("Paystack-Signature"), request.headers.get("x-paystack-signature"), config.paystack_webhook_secrets, config.paystack_secret_key, config.paystack_allow_legacy_signature):
        raise HTTPException(status_code=401)
    try:
        await persist_webhook(session, raw)
    except (TypeError, ValueError) as exc:
        raise HTTPException(status_code=400) from exc
    return {"accepted": True}
