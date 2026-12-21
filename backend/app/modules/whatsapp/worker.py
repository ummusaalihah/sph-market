from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import aliased

from . import meta
from .conversation import respond
from .models import Conversation, Message
from .schemas import Content
from .service import enqueue, log, mock_send, open_window, simulator


async def process(session, config):
    now = datetime.now(UTC)
    providers = ["mock"] if simulator(config) else []
    if config.whatsapp_bot_enabled:
        providers.append("meta")
    older = aliased(Message)
    blocked = (
        select(older.id)
        .where(
            older.conversation_id == Message.conversation_id,
            older.id < Message.id,
            older.status.in_(["pending", "sending"]),
            (older.direction == "in") == (Message.direction == "in"),
        )
        .exists()
    )
    pair = (
        await session.execute(
            select(Conversation, Message)
            .join(Message)
            .where(
                Conversation.provider.in_(providers),
                Conversation.business
                == (
                    "sandbox" if simulator(config) else config.whatsapp_phone_number_id
                ),
                Message.status.in_(["pending", "sending"]),
                Message.due <= now,
                ~blocked,
            )
            .order_by(Message.id)
            .limit(1)
            .with_for_update(skip_locked=True)
        )
    ).first()
    if not pair:
        return 0
    chat, row = pair
    delay = 0
    row.attempts += 1
    if row.direction == "in":
        before = chat.state
        try:
            async with session.begin_nested():
                if chat.mode == "bot":
                    reply = await respond(
                        session, chat, Content.model_validate(row.content), config
                    )
                    if reply:
                        enqueue(
                            session,
                            chat,
                            reply,
                            direction="ack" if chat.mode == "human" else "bot",
                            error=row.error,
                        )
                row.status = "processed"
                row.transition = f"{before} → {chat.state}"
        except Exception as exc:  # noqa: BLE001 - isolate poison messages
            row.error = type(exc).__name__
            row.status = "failed" if row.attempts >= 5 else "pending"
    elif row.status == "sending":
        row.status = "ambiguous"
    elif (row.direction == "bot" and chat.mode != "bot") or not open_window(chat):
        row.status = "suppressed"
    elif chat.provider == "mock":
        row.status, row.external = mock_send(chat, row)
    else:
        row.status = "sending"
        row.due = now + timedelta(minutes=2)
        recipient, body, mid = chat.sender, Content.model_validate(row.content), row.id
        await session.commit()
        outcome = await meta.send(config, recipient, body)
        row = await session.get(
            Message, mid, with_for_update=True, populate_existing=True
        )
        if row.status != "sending":
            return 1
        row.status, row.external, row.error = (
            outcome.status,
            outcome.external,
            outcome.error,
        )
        delay = outcome.delay
    if row.status in ("pending", "retryable"):
        row.status = "failed" if row.attempts >= 5 else "pending"
        row.due = now + timedelta(seconds=max(delay, 2**row.attempts))
    log.info(
        "WhatsApp work processed",
        extra={
            "message_id": row.id,
            "delivery_status": row.status,
            "transition": row.transition,
            "error_code": row.error,
        },
    )
    await session.commit()
    return 1
