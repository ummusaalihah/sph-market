# ruff: noqa: B008
import hmac
import json
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import get_db
from app.modules.customers.models import Customer
from app.modules.customers.schemas import normalize_phone
from app.modules.notifications.models import Notification
from app.modules.notifications.webhooks import verify_meta_signature

router = APIRouter(tags=["webhooks"])


@router.get("/webhooks/whatsapp")
async def verify_subscription(request: Request):
    params = request.query_params
    token = request.app.state.settings.whatsapp_verify_token
    if (
        params.get("hub.mode") != "subscribe"
        or not token
        or not hmac.compare_digest(params.get("hub.verify_token", ""), token)
    ):
        raise HTTPException(status_code=403)
    challenge = params.get("hub.challenge", "")
    if not challenge.isdigit() or len(challenge) > 100:
        raise HTTPException(status_code=400)
    return Response(challenge, media_type="text/plain")


async def apply_preference(session, message):
    if (
        not isinstance(message, dict)
        or message.get("type") != "text"
        or not isinstance(message.get("text"), dict)
    ):
        return
    command = str(message["text"].get("body", "")).strip().upper()
    if command not in ("START SPH UPDATES", "STOP"):
        return
    try:
        phone = normalize_phone("+" + str(message["from"]))
        stamp = datetime.fromtimestamp(int(message["timestamp"]), UTC)
    except KeyError, TypeError, ValueError, OverflowError, OSError:
        return
    if stamp > datetime.now(UTC):
        return
    customer = await session.scalar(
        select(Customer).where(Customer.phone_number == phone).with_for_update()
    )
    if not customer:
        return
    last = (
        customer.whatsapp_changed_at
        or customer.whatsapp_consent_at
        or customer.created_at
    )
    if stamp < last or (stamp == last and command != "STOP"):
        return
    customer.whatsapp_verified_at = stamp
    customer.whatsapp_changed_at = stamp
    customer.whatsapp_consent_at = stamp if command == "START SPH UPDATES" else None
    await session.flush()


@router.post("/webhooks/whatsapp")
async def receive_status(request: Request, session: AsyncSession = Depends(get_db)):
    raw = await request.body()
    if len(raw) > 65536 or not verify_meta_signature(
        raw,
        request.headers.get("x-hub-signature-256"),
        request.app.state.settings.whatsapp_app_secret,
    ):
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
        if not isinstance(entry, dict) or not isinstance(
            entry.get("changes", []), list
        ):
            raise HTTPException(status_code=400)
        for change in entry.get("changes", []):
            if not isinstance(change, dict) or not isinstance(
                change.get("value", {}), dict
            ):
                raise HTTPException(status_code=400)
            value = change.get("value", {})
            metadata = value.get("metadata", {})
            destination = request.app.state.settings.whatsapp_phone_number_id
            if (
                destination
                and isinstance(metadata, dict)
                and metadata.get("phone_number_id") == destination
                and isinstance(value.get("messages"), list)
            ):
                for message in value["messages"]:
                    await apply_preference(session, message)
            items = change.get("value", {}).get("statuses", [])
            if not isinstance(items, list):
                raise HTTPException(status_code=400)
            statuses.extend(items)
    for item in statuses:
        if (
            not isinstance(item, dict)
            or not isinstance(item.get("id"), str)
            or item.get("status") not in {"sent", "delivered", "read", "failed"}
        ):
            raise HTTPException(status_code=400)
        row = await session.scalar(
            select(Notification)
            .where(Notification.provider_message_id == item["id"])
            .with_for_update()
        )
        if row is None:
            await session.rollback()
            raise HTTPException(status_code=503)
        state = item["status"]
        rank = {"sent": 1, "delivered": 2, "read": 3}
        if state in rank and rank[state] > rank.get(row.status, 0):
            row.status = state
            try:
                stamp = datetime.fromtimestamp(
                    int(item.get("timestamp", datetime.now(UTC).timestamp())), UTC
                )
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
