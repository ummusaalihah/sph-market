"""One-to-one Cloud API transport. Only server-selected media hosts are allowed."""

import re
from datetime import UTC, datetime
from typing import Literal
from urllib.parse import urlsplit

import httpx
from pydantic import Field
from sqlalchemy import select

from .models import Message
from .schemas import Content, Incoming, Strict


class Outcome(Strict):
    status: Literal["accepted", "retryable", "failed", "ambiguous"]
    external: str | None = None
    error: (
        Literal["configuration", "rate_limit", "rejected", "unknown", "connect"] | None
    ) = None
    delay: int = 0


class Status(Strict):
    id: str = Field(min_length=1, max_length=256)
    status: Literal["sent", "delivered", "read", "failed"]


def normalize(data, business):
    stamp = datetime.fromtimestamp(int(data["timestamp"]), UTC)
    if stamp > datetime.now(UTC) or not re.fullmatch(r"[1-9][0-9]{7,14}", data["from"]):
        raise ValueError
    kind = data["type"]
    if not isinstance(kind, str):
        raise TypeError
    content = {"kind": "unsupported", "reply_to": data.get("context", {}).get("id")}
    if kind == "text":
        content.update(kind=kind, text=data[kind]["body"])
    elif kind == "interactive":
        item = data[kind]
        if item["type"] in ("button_reply", "list_reply"):
            content.update(
                kind="button" if item["type"] == "button_reply" else "row",
                text=item[item["type"]]["id"],
            )
    elif kind in ("image", "document"):
        item = data[kind]
        if not re.fullmatch(r"[0-9]{1,64}", item["id"]):
            raise ValueError
        if item.get("mime_type") in (
            ["image/jpeg", "image/png"] if kind == "image" else ["application/pdf"]
        ):
            content.update(kind=kind, media=item["id"], text=item.get("caption", ""))
    return Incoming(
        business=business,
        provider="meta",
        sender=data["from"],
        external=data["id"],
        stamp=stamp,
        content=Content(**content),
    )


async def apply_status(session, business, item):
    status = Status(id=item["id"], status=item["status"])
    row = await session.scalar(
        select(Message)
        .filter_by(provider="meta", business=business, external=status.id)
        .where(Message.direction != "in")
        .with_for_update()
    )
    if not row:
        return False
    rank = {"accepted": 0, "sent": 1, "failed": 2, "delivered": 3, "read": 4}
    if rank[status.status] > rank.get(row.status, 0):
        row.status = status.status
        row.error = "delivery_failed" if status.status == "failed" else None
    return True


def payload(recipient, body, config):
    kind = body.kind
    msg = {"messaging_product": "whatsapp", "to": recipient, "type": kind}
    if body.reply_to:
        msg["context"] = {"message_id": body.reply_to}
    if kind == "text":
        msg[kind] = {"body": body.text, "preview_url": False}
    elif kind in ("image", "document"):
        if body.media.isdigit():
            media = {"id": body.media}
        elif config.r2_public_base_url.startswith("https://") and body.media.startswith(
            config.r2_public_base_url.rstrip("/") + "/"
        ):
            media = {"link": body.media}
        else:
            raise ValueError("Untrusted media")
        msg[kind] = {**media, "caption": body.text}
    elif kind in ("buttons", "list"):
        msg["type"] = "interactive"
        if kind == "buttons":
            action = {
                "buttons": [
                    {"type": "reply", "reply": {"id": c.id, "title": c.title}}
                    for c in body.choices
                ]
            }
        else:
            action = {
                "button": "Choose",
                "sections": [{"rows": [c.model_dump() for c in body.choices]}],
            }
        msg["interactive"] = {
            "type": "button" if kind == "buttons" else "list",
            "body": {"text": body.text},
            "action": action,
        }
    else:
        raise ValueError("Templates require the notification outbox")
    return msg


def headers(config):
    return {"Authorization": "Bearer " + config.whatsapp_access_token}


async def send(config, recipient, body, transport=None):
    try:
        data = payload(recipient, body, config)
    except ValueError:
        return Outcome(status="failed", error="configuration")
    url = f"https://graph.facebook.com/{config.whatsapp_api_version}/{config.whatsapp_phone_number_id}/messages"
    try:
        async with httpx.AsyncClient(
            timeout=8, transport=transport, follow_redirects=False
        ) as client:
            res = await client.post(url, headers=headers(config), json=data)
    except httpx.ConnectError, httpx.ConnectTimeout:
        return Outcome(status="retryable", error="connect")
    except httpx.HTTPError:
        return Outcome(status="ambiguous", error="unknown")
    if res.status_code == 429:
        delay = res.headers.get("retry-after", "")
        return Outcome(
            status="retryable",
            error="rate_limit",
            delay=int(delay) if re.fullmatch("[0-9]{1,7}", delay) else 60,
        )
    if res.status_code in (401, 403):
        return Outcome(status="failed", error="configuration")
    if 400 <= res.status_code < 500 and res.status_code != 408:
        return Outcome(status="failed", error="rejected")
    if res.is_success:
        try:
            external = res.json()["messages"][0]["id"]
            if isinstance(external, str) and external.startswith("wamid."):
                return Outcome(status="accepted", external=external)
        except KeyError, IndexError, TypeError, ValueError:
            pass
    return Outcome(status="ambiguous", error="unknown")


async def download(config, media, kind, transport=None):
    if not re.fullmatch("[0-9]{1,64}", media):
        raise ValueError
    url = f"https://graph.facebook.com/{config.whatsapp_api_version}/{media}"
    async with httpx.AsyncClient(
        headers=headers(config), timeout=8, follow_redirects=False, transport=transport
    ) as client:
        response = await client.get(
            url, params={"phone_number_id": config.whatsapp_phone_number_id}
        )
        response.raise_for_status()
        info = response.json()
        location = urlsplit(info["url"])
        allowed = (
            {"image/jpeg": b"\xff\xd8\xff", "image/png": b"\x89PNG\r\n\x1a\n"}
            if kind == "image"
            else {"application/pdf": b"%PDF-"}
        )
        mime = info["mime_type"]
        limit = 5 * 1024 * 1024
        if (
            info["id"] != media
            or mime not in allowed
            or location.scheme != "https"
            or location.netloc != "lookaside.fbsbx.com"
            or int(info["file_size"]) > limit
        ):
            raise ValueError
        async with client.stream("GET", info["url"]) as result:
            result.raise_for_status()
            if result.headers.get("content-type", "").split(";")[0] != mime:
                raise ValueError
            data = bytearray()
            async for chunk in result.aiter_bytes(65536):
                if len(data) + len(chunk) > limit:
                    raise ValueError
                data.extend(chunk)
            if not data.startswith(allowed[mime]) or len(data) != int(
                info["file_size"]
            ):
                raise ValueError
            if kind == "image":
                import asyncio

                from app.modules.catalogue.image_storage import validate_image

                await asyncio.to_thread(validate_image, bytes(data), mime)
            elif not data.rstrip().endswith(b"%%EOF"):
                raise ValueError
            return bytes(data), mime
