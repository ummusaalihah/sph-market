# ruff: noqa: B008
import hmac
import json
from datetime import UTC, datetime
from hashlib import sha256
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import get_db
from app.modules.audit.models import AuditLog
from app.modules.customers.models import Customer
from app.modules.customers.schemas import normalize_phone
from app.modules.notifications.models import Notification
from app.modules.notifications.webhooks import verify_meta_signature
from app.modules.whatsapp.meta import apply_status, normalize
from app.modules.whatsapp.service import accept

router = APIRouter(tags=["webhooks"])


@router.get("/webhooks/whatsapp")
async def verify_subscription(request: Request):
    params = request.query_params
    token = request.app.state.settings.whatsapp_verify_token
    if (
        params.get("hub.mode") != "subscribe"
        or not token
        or not hmac.compare_digest(
            params.get("hub.verify_token", "").encode(), token.encode()
        )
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
    config = request.app.state.settings
    raw = bytearray()
    async for chunk in request.stream():
        if len(raw) + len(chunk) > 65536:
            raise HTTPException(403)
        raw.extend(chunk)
    raw = bytes(raw)
    if not verify_meta_signature(
        raw,
        request.headers.get("x-hub-signature-256"),
        request.app.state.settings.whatsapp_app_secret,
    ):
        raise HTTPException(status_code=403)
    try:
        body = json.loads(raw)
    except (ValueError, UnicodeDecodeError, RecursionError) as exc:
        raise HTTPException(status_code=400) from exc
    if not isinstance(body, dict) or body.get("object") != "whatsapp_business_account":
        raise HTTPException(status_code=400)
    codes = set()
    statuses = []
    entries = body.get("entry", [])
    if not isinstance(entries, list) or (config.whatsapp_bot_enabled and not entries):
        raise HTTPException(status_code=400)
    for entry in entries:
        if not isinstance(entry, dict) or not isinstance(
            entry.get("changes", []), list
        ):
            raise HTTPException(status_code=400)
        if config.whatsapp_bot_enabled and not entry.get("changes"):
            raise HTTPException(400)
        for change in entry.get("changes", []):
            if not isinstance(change, dict) or not isinstance(
                change.get("value", {}), dict
            ):
                raise HTTPException(status_code=400)
            value = change.get("value", {})
            if not isinstance(value, dict):
                raise HTTPException(400)
            metadata = value.get("metadata", {})
            destination = request.app.state.settings.whatsapp_phone_number_id
            if config.whatsapp_bot_enabled:
                if (
                    not any(value.get(k) for k in ("messages", "statuses", "errors"))
                    or entry.get("id") != config.whatsapp_business_account_id
                    or not isinstance(metadata, dict)
                    or metadata.get("phone_number_id") != destination
                    or change.get("field") != "messages"
                    or not isinstance(value.get("messages", []), list)
                ):
                    raise HTTPException(400)
                errors = value.get("errors", [])
                if not isinstance(errors, list):
                    raise HTTPException(400)
                for error in errors:
                    if (
                        not isinstance(error, dict)
                        or type(error.get("code")) is not int
                        or not 0 <= error["code"] <= 2147483647
                    ):
                        raise HTTPException(400)
                    codes.add(error["code"])
                for message in value.get("messages", []):
                    try:
                        event = normalize(message, destination)
                    except (
                        ValueError,
                        TypeError,
                        KeyError,
                        AttributeError,
                        OverflowError,
                        OSError,
                    ) as exc:
                        raise HTTPException(400) from exc
                    if event.content.text.upper() not in ("STOP", "START SPH UPDATES"):
                        await accept(session, event)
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
    if codes:
        # Deduplicate signed retries without persisting provider text or customer data.
        digest = sha256(raw).digest()
        await session.execute(
            insert(AuditLog)
            .values(
                id=UUID(bytes=digest[:16]),
                actor_type="system",
                action="whatsapp.provider_error",
                entity_type="whatsapp_webhook",
                entity_id=digest.hex(),
                new_values={"codes": sorted(codes)},
            )
            .on_conflict_do_nothing()
        )
    for item in statuses:
        if (
            not isinstance(item, dict)
            or not isinstance(item.get("id"), str)
            or not 1 <= len(item["id"].strip()) <= 256
            or "\x00" in item["id"]
            or not isinstance(item.get("status"), str)
            or item.get("status") not in {"sent", "delivered", "read", "failed"}
        ):
            raise HTTPException(status_code=400)
        if config.whatsapp_bot_enabled and await apply_status(
            session, config.whatsapp_phone_number_id, item
        ):
            continue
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
