import logging
from datetime import UTC, datetime, timedelta
from uuid import uuid4

from sqlalchemy import select, update
from sqlalchemy.dialects.postgresql import insert

from .models import Conversation, Message
from .schemas import Content, Incoming

log = logging.getLogger(__name__)


def simulator(config):
    return (
        config.whatsapp_simulator_enabled
        and config.app_env != "production"
        and config.payment_provider == "mock"
        and config.notification_provider == "mock"
    )


async def accept(
    session, event: Incoming, delay=0, fail=False, *, attachment=None, mime=None
):
    scope = {"provider": event.provider, "business": event.business}
    identity = dict(**scope, sender=event.sender)
    await session.execute(
        insert(Conversation).values(**identity).on_conflict_do_nothing()
    )
    chat = await session.scalar(
        select(Conversation)
        .filter_by(**identity)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    now = datetime.now(UTC)
    mid = await session.scalar(
        insert(Message)
        .values(
            **scope,
            conversation_id=chat.id,
            external=event.external,
            attachment=attachment,
            mime=mime,
            stamp=event.stamp,
            direction="in",
            content=event.content.model_dump(),
            status="pending",
            due=now + timedelta(seconds=delay),
            error="simulate_failure" if fail else None,
        )
        .on_conflict_do_nothing()
        .returning(Message.id)
    )
    if mid and chat.mode == "human":
        # A later resume must never replay messages accepted during takeover.
        await session.execute(
            update(Message)
            .where(Message.id == mid)
            .values(status="processed", transition="human")
        )
    if mid:
        chat.last_in = max(chat.last_in or event.stamp, event.stamp)
        chat.updated_at = now
        chat.unread = True
        if chat.mode == "resolved":
            chat.mode = "bot"
    log.info(
        "WhatsApp accepted" if mid else "WhatsApp duplicate", extra={"message_id": mid}
    )
    return chat.id


def enqueue(session, chat, content: Content, direction="bot", error=None):
    now = datetime.now(UTC)
    session.add(
        Message(
            provider=chat.provider,
            business=chat.business,
            conversation_id=chat.id,
            stamp=now,
            due=now,
            direction=direction,
            content=content.model_dump(),
            status="internal" if direction == "note" else "pending",
            error=error,
        )
    )
    chat.updated_at = now


def open_window(chat):
    return chat.last_in and chat.last_in > datetime.now(UTC) - timedelta(hours=24)


async def pause(session, chat, reason):
    chat.mode = "human"
    chat.reason = reason
    await session.execute(
        update(Message)
        .where(
            Message.conversation_id == chat.id,
            Message.direction.in_(["bot", "in"]),
            Message.status == "pending",
        )
        .values(status="suppressed")
    )


def mock_send(chat, row):
    if chat.outage:
        return "retryable", None
    if row.error == "simulate_failure":
        return "failed", None
    return "delivered", "mock-" + uuid4().hex
