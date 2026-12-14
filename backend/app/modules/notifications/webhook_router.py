# ruff: noqa: B008
import hmac
import json
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import get_db
from app.modules.notifications.models import Notification
from app.modules.notifications.webhooks import verify_meta_signature

router = APIRouter(tags=["webhooks"])


@router.get("/webhooks/whatsapp")
async def verify_subscription(request: Request):
    params = request.query_params
    token = request.app.state.settings.whatsapp_verify_token
    if params.get("hub.mode") != "subscribe" or not token or not hmac.compare_digest(params.get("hub.verify_token", ""), token):
        raise HTTPException(status_code=403)
    challenge = params.get("hub.challenge", "")
    if not challenge.isdigit() or len(challenge) > 100:
        raise HTTPException(status_code=400)
    return Response(challenge, media_type="text/plain")


@router.post("/webhooks/whatsapp")
async def receive_status(request: Request, session: AsyncSession = Depends(get_db)):
    raw = await request.body()
    if len(raw) > 65536 or not verify_meta_signature(raw, request.headers.get("x-hub-signature-256"), request.app.state.settings.whatsapp_app_secret):
        raise HTTPException(status_code=403)
    try:
        body = json.loads(raw)
    except (ValueError, UnicodeDecodeError) as exc:
        raise HTTPException(status_code=400) from exc
    if not isinstance(body, dict) or body.get("object") != "whatsapp_business_account":
        raise HTTPException(status_code=400)
    statuses = []
    entries = body.get("entry", [])
    if not isinstance(entries, list):
        raise HTTPException(status_code=400)
    for entry in entries:
        if not isinstance(entry, dict) or not isinstance(entry.get("changes", []), list):
            raise HTTPException(status_code=400)
        for change in entry.get("changes", []):
            if not isinstance(change, dict) or not isinstance(change.get("value", {}), dict):
                raise HTTPException(status_code=400)
            items = change.get("value", {}).get("statuses", [])
            if not isinstance(items, list):
                raise HTTPException(status_code=400)
            statuses.extend(items)
    for item in statuses:
        if not isinstance(item, dict) or not isinstance(item.get("id"), str) or item.get("status") not in {"sent", "delivered", "read", "failed"}:
            raise HTTPException(status_code=400)
        row = await session.scalar(select(Notification).where(Notification.provider_message_id == item["id"]).with_for_update())
        if row is None:
            await session.rollback()
            raise HTTPException(status_code=503)
        state = item["status"]
        rank = {"sent": 1, "delivered": 2, "read": 3}
        if state in rank and rank[state] > rank.get(row.status, 0):
            row.status = state
            try:
                stamp = datetime.fromtimestamp(int(item.get("timestamp", datetime.now(UTC).timestamp())), UTC)
            except (ValueError, TypeError, OverflowError) as exc:
                raise HTTPException(status_code=400) from exc
            if state == "sent":
                row.sent_at = row.sent_at or stamp
            elif state == "delivered":
                row.delivered_at = stamp
            else:
                row.read_at = stamp
        elif state == "failed" and row.status not in {"delivered", "read"}:
            row.status = "failed"
            row.requires_review = True
            row.last_error = "provider_delivery_failed"
    await session.commit()
    return {"accepted": True}
