# ruff: noqa: B008
import asyncio
from datetime import UTC, datetime, timedelta
from typing import Literal
from uuid import UUID

import httpx
from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from fastapi.routing import APIRoute
from pydantic import Field
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import get_db
from app.modules.catalogue.image_storage import validate_image
from app.modules.catalogue.router import staff_permission
from app.modules.identity.dependencies import require_permission
from app.modules.identity.models import Permission, Role, User
from app.modules.orders.models import CheckoutRequest
from app.modules.orders.service import check_public_rate_limit

from .inbox import manage
from .meta import download
from .models import Conversation, Handoff, Message
from .schemas import Content, Incoming, Strict
from .service import accept, simulator


class BoundedRoute(APIRoute):
    def get_route_handler(self):
        original = super().get_route_handler()

        async def bounded(request: Request):
            if request.method == "POST":
                length = request.headers.get("content-length", "")
                if (
                    not length.isdecimal()
                    or len(length) > 7
                    or int(length) > (5242880 if self.endpoint is upload else 32768)
                    or "transfer-encoding" in request.headers
                ):
                    raise HTTPException(413)
            return await original(request)

        return bounded


router = APIRouter(tags=["WhatsApp"])


async def enabled(request: Request):
    if not simulator(request.app.state.settings):
        raise HTTPException(404)


dev = APIRouter(
    prefix="/dev/whatsapp",
    route_class=BoundedRoute,
    dependencies=[
        Depends(enabled),
        Depends(require_permission("conversations.simulate")),
    ],
)


class Simulation(Strict):
    sender: str = Field(pattern=r"^demo-[a-zA-Z0-9_-]{1,32}$")
    key: UUID
    content: Content
    delay: int = Field(default=0, ge=0, le=120)
    fail: bool = False


async def rate(request, session):
    if await check_public_rate_limit(
        session,
        action="chat",
        ip=str(request.state.user.id),
        secret=request.app.state.settings.jwt_secret,
        limit=60,
        window_seconds=60,
    ):
        raise HTTPException(429)


@dev.post("/messages")
async def simulate(
    data: Simulation, request: Request, session: AsyncSession = Depends(get_db)
):
    await rate(request, session)
    if data.content.media and data.content.media not in ("sample.jpg", "sample.pdf"):
        raise HTTPException(422)
    try:
        event = Incoming(
            provider="mock",
            business="sandbox",
            sender=data.sender,
            external=str(data.key),
            stamp=datetime.now(UTC),
            content=data.content,
        )
    except ValueError as exc:
        raise HTTPException(422) from exc
    cid = await accept(session, event, data.delay, data.fail)
    await session.commit()
    return {"id": cid}


@dev.post("/attachments/{sender}/{key}")
async def upload(
    sender: str, key: UUID, request: Request, session: AsyncSession = Depends(get_db)
):
    await rate(request, session)
    mime = request.headers.get("content-type")
    buffer = bytearray()
    async for chunk in request.stream():
        if len(buffer) + len(chunk) > 5242880:
            raise HTTPException(413)
        buffer.extend(chunk)
    data = bytes(buffer)
    try:
        if mime in ("image/jpeg", "image/png"):
            await asyncio.to_thread(validate_image, data, mime)
            kind = "image"
        elif (
            mime == "application/pdf"
            and data.startswith(b"%PDF-")
            and data.rstrip().endswith(b"%%EOF")
            and len(data) <= 5242880
        ):
            kind = "document"
        else:
            raise ValueError
        item = Simulation(
            sender=sender, key=key, content=Content(kind=kind, media="private")
        )
    except ValueError as exc:
        raise HTTPException(422) from exc
    event = Incoming(
        provider="mock",
        business="sandbox",
        sender=item.sender,
        external=str(key),
        stamp=datetime.now(UTC),
        content=item.content,
    )
    cid = await accept(session, event, attachment=data, mime=mime)
    await session.commit()
    return {"id": cid}


def summary(chat):
    return {
        "id": chat.id,
        "name": chat.sender if chat.provider == "mock" else "***" + chat.sender[-4:],
        "state": chat.state,
        "mode": chat.mode,
        "assigned": chat.assigned,
        "reason": chat.reason,
        "unread": chat.unread,
        "updated": chat.updated_at,
        "outage": chat.outage,
        "last_in": chat.last_in,
    }


async def get_chat(session, cid, provider, lock=False, *, business="sandbox"):
    q = select(Conversation).filter_by(id=cid, provider=provider, business=business)
    chat = await session.scalar(q.with_for_update() if lock else q)
    if not chat:
        raise HTTPException(404)
    return chat


async def history(session, chat, before, staff=False):
    q = select(Message).filter_by(conversation_id=chat.id)
    if before:
        q = q.where(Message.id < before)
    if not staff:
        q = q.where(Message.direction != "note")
    rows = (await session.scalars(q.order_by(Message.id.desc()).limit(50))).all()
    return {
        **summary(chat),
        "messages": [
            {
                "id": m.id,
                "external": m.external,
                "direction": m.direction,
                "content": (
                    {"kind": "text", "text": "Private checkout link"}
                    if staff and "#wa=" in m.content.get("text", "")
                    else m.content
                ),
                "status": m.status,
                "stamp": m.stamp,
                "transition": m.transition,
                "error": m.error,
                "attempts": m.attempts,
            }
            for m in reversed(rows)
        ],
    }


@dev.get("/conversations")
async def chats(session: AsyncSession = Depends(get_db), offset: int = Query(0, ge=0)):
    return [
        summary(c)
        for c in await session.scalars(
            select(Conversation)
            .filter_by(provider="mock")
            .order_by(Conversation.updated_at.desc())
            .offset(offset)
            .limit(20)
        )
    ]


@dev.get("/conversations/{cid}")
async def detail(
    cid: UUID, before: int | None = None, session: AsyncSession = Depends(get_db)
):
    return await history(session, await get_chat(session, cid, "mock"), before)


@dev.post("/conversations/{cid}/{action}")
async def control(
    cid: UUID,
    action: Literal["expire", "reset", "outage", "read", "retry"],
    request: Request,
    session: AsyncSession = Depends(get_db),
):
    await rate(request, session)
    chat = await get_chat(session, cid, "mock", True)
    q = update(Message).where(Message.conversation_id == cid)
    if action == "expire":
        chat.last_in = datetime.now(UTC) - timedelta(days=2)
    if action == "outage":
        chat.outage = not chat.outage
    if action == "read":
        await session.execute(
            q.where(Message.status == "delivered").values(status="read")
        )
    if action == "retry":
        await session.execute(
            q.where(
                Message.status == "failed", Message.direction.in_(["bot", "staff"])
            ).values(status="pending", attempts=0, error=None, due=datetime.now(UTC))
        )
    if action == "reset":
        revision = chat.context.get("revision", 0) + 1
        chat.state, chat.context, chat.mode, chat.assigned, chat.reason, chat.outage = (
            "idle",
            {"revision": revision},
            "bot",
            None,
            None,
            False,
        )
        await session.execute(
            q.where(Message.status == "pending").values(status="suppressed")
        )
    await session.commit()
    return summary(chat)


admin = APIRouter(
    prefix="/admin/conversations",
    route_class=BoundedRoute,
    dependencies=[Depends(staff_permission("conversations.read"))],
)


def channel(request):
    return "mock" if simulator(request.app.state.settings) else "meta"


def business(request):
    return (
        "sandbox"
        if channel(request) == "mock"
        else request.app.state.settings.whatsapp_phone_number_id
    )


@admin.get("")
async def inbox(
    request: Request,
    search: str = Query("", max_length=64),
    view: Literal["all", "mine", "unread", "waiting", "active", "resolved"] = "all",
    offset: int = Query(0, ge=0),
    session: AsyncSession = Depends(get_db),
):
    preview = (
        select(Message.content["text"].astext)
        .where(Message.conversation_id == Conversation.id, Message.direction == "in")
        .order_by(Message.id.desc())
        .limit(1)
        .scalar_subquery()
    )
    q = select(Conversation, preview).where(
        Conversation.provider == channel(request),
        Conversation.business == business(request),
    )
    if search:
        q = q.where(Conversation.sender.icontains(search, autoescape=True))
    if view == "mine":
        q = q.where(Conversation.assigned == request.state.user.id)
    if view == "waiting":
        q = q.where(Conversation.mode == "human", Conversation.assigned.is_(None))
    if view == "active":
        q = q.where(Conversation.mode != "resolved")
    if view == "resolved":
        q = q.where(Conversation.mode == "resolved")
    if view == "unread":
        q = q.where(Conversation.unread.is_(True))
    rows = await session.execute(
        q.order_by(Conversation.updated_at.desc(), Conversation.id)
        .offset(offset)
        .limit(20)
    )
    return [{**summary(c), "preview": (p or "")[:65]} for c, p in rows]


def agents():
    return (
        select(User)
        .join(Role)
        .where(
            User.is_active.is_(True),
            Role.permissions.any(Permission.code == "conversations.respond"),
        )
    )


@admin.get("/agents")
async def staff(
    session: AsyncSession = Depends(get_db),
    user=Depends(require_permission("conversations.assign")),
):
    return [
        {"id": u.id, "name": u.full_name}
        for u in await session.scalars(agents().order_by(User.full_name).limit(100))
    ]


@admin.get(
    "/diagnostics", dependencies=[Depends(require_permission("audit_logs.read"))]
)
async def diagnostics(request: Request, session: AsyncSession = Depends(get_db)):
    provider = channel(request)
    pending = Message.status.in_(["pending", "sending"])
    stats = (
        (
            await session.execute(
                select(
                    func.count()
                    .filter(pending, Message.direction == "in")
                    .label("pending_in"),
                    func.count()
                    .filter(pending, Message.direction != "in")
                    .label("pending_out"),
                    func.min(Message.created_at)
                    .filter(pending)
                    .label("oldest_pending"),
                    func.count()
                    .filter(Message.status.in_(["failed", "ambiguous"]))
                    .label("review"),
                ).where(
                    Message.provider == provider, Message.business == business(request)
                )
            )
        )
        .mappings()
        .one()
    )
    waiting = await session.scalar(
        select(func.count())
        .select_from(Conversation)
        .filter_by(
            provider=provider, business=business(request), mode="human", assigned=None
        )
    )
    return {
        **stats,
        "waiting": waiting,
        "provider": provider
        if provider == "mock" or request.app.state.settings.whatsapp_bot_enabled
        else "disabled",
        "embedded_worker": getattr(request.app.state, "worker_health", None),
    }


@admin.get("/{cid}")
async def thread(
    cid: UUID,
    request: Request,
    before: int | None = None,
    session: AsyncSession = Depends(get_db),
):
    result = await history(
        session,
        await get_chat(session, cid, channel(request), business=business(request)),
        before,
        True,
    )
    if any(p.code == "orders.read" for p in request.state.user.role.permissions):
        linked = await session.scalars(
            select(CheckoutRequest.result)
            .join(Handoff, Handoff.checkout_key == CheckoutRequest.idempotency_key)
            .where(Handoff.conversation_id == cid, CheckoutRequest.scope == "web")
            .order_by(Handoff.created_at.desc())
            .limit(10)
        )
        result["orders"] = [
            {"id": order["id"], "reference": order["reference"]}
            for group in linked
            for order in group["orders"]
        ][:10]
    return result


class Operation(Strict):
    action: Literal["assign", "takeover", "resolve", "resume", "reply", "note", "read"]
    text: str = Field(default="", max_length=4096, pattern=r"^[^\x00]*$")
    assigned: UUID | None = None


@admin.post("/{cid}")
async def operate(
    cid: UUID,
    data: Operation,
    request: Request,
    session: AsyncSession = Depends(get_db),
    user=Depends(staff_permission("conversations.respond")),
):
    await rate(request, session)
    if data.action in ("reply", "note") and not data.text:
        raise HTTPException(422)
    if data.assigned and not await session.scalar(
        agents().where(User.id == data.assigned)
    ):
        raise HTTPException(422)
    chat = await get_chat(
        session, cid, channel(request), True, business=business(request)
    )
    if (
        data.action == "reply"
        and chat.provider == "meta"
        and not request.app.state.settings.whatsapp_bot_enabled
    ):
        raise HTTPException(409, "WhatsApp delivery is disabled")
    await manage(session, chat, user, data)
    return summary(chat)


@dev.get("/conversations/{cid}/media/{mid}")
@admin.get("/{cid}/media/{mid}")
async def attachment(
    cid: UUID, mid: int, request: Request, session: AsyncSession = Depends(get_db)
):
    config = request.app.state.settings
    mock = simulator(config)
    if not mock and not config.whatsapp_bot_enabled:
        raise HTTPException(404)
    await rate(request, session)
    row = await session.scalar(
        select(Message).filter_by(
            id=mid,
            conversation_id=cid,
            direction="in",
            business="sandbox" if mock else config.whatsapp_phone_number_id,
            provider=channel(request),
        )
    )
    if (
        not row
        or row.stamp < datetime.now(UTC) - timedelta(days=7)
        or row.content["kind"] not in ("image", "document")
    ):
        raise HTTPException(404)
    media, kind = row.content["media"], row.content["kind"]
    if mock:
        if media != "private":
            raise HTTPException(404)
        data = await session.scalar(select(Message.attachment).where(Message.id == mid))
        mime = row.mime
        if not data:
            raise HTTPException(404)
    else:
        await session.commit()
        try:
            data, mime = await download(config, media, kind)
        except (ValueError, TypeError, KeyError, httpx.HTTPError) as exc:
            raise HTTPException(502) from exc
    return Response(
        data,
        media_type=mime,
        headers={
            "Cache-Control": "private, no-store",
            "X-Content-Type-Options": "nosniff",
            "Content-Disposition": "attachment",
        },
    )


router.include_router(dev)
router.include_router(admin)
