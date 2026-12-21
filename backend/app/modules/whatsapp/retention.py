"""Opt-in retention. Keep message identities and consumed checkout evidence."""

from datetime import UTC, datetime, timedelta
from time import monotonic

from sqlalchemy import or_, select

from .models import Conversation, Handoff, Message
from .schemas import Content
from .service import simulator


def retention_job(config):
    next_run = 0.0

    async def run(session):
        nonlocal next_run
        if monotonic() < next_run:
            return 0
        count = await purge(session, config)
        next_run = monotonic() + (5 if count >= 100 else 600)
        return count

    return run


async def purge(session, config):
    mock = simulator(config)
    if not mock and not config.whatsapp_bot_enabled:
        return 0
    now = datetime.now(UTC)
    scope = (
        Conversation.provider == ("mock" if mock else "meta"),
        Conversation.business
        == ("sandbox" if mock else config.whatsapp_phone_number_id),
    )
    expired_media = (
        (Message.stamp < now - timedelta(days=7))
        & (Message.direction == "in")
        & Message.content["media"].astext.is_not(None)
    )
    expired_text = (
        (Conversation.mode == "resolved")
        & (Conversation.updated_at < now - timedelta(days=30))
        & (Message.content["text"].astext != "[Expired]")
    )
    expired_links = (Message.stamp < now - timedelta(minutes=10)) & Message.content[
        "text"
    ].astext.contains("#wa=")
    rows = (
        await session.execute(
            select(Message, expired_text, expired_media)
            .join(Conversation)
            .where(
                *scope,
                Message.status.not_in(["pending", "sending"]),
                or_(expired_media, expired_text, expired_links),
            )
            .order_by(Message.id)
            .limit(100)
            .with_for_update(skip_locked=True)
        )
    ).all()
    for row, redact, media in rows:
        row.attachment = row.mime = None
        if redact:
            row.content = Content(text="[Expired]").model_dump()
        elif media:
            row.content = Content(text="[Attachment expired]").model_dump()
        else:
            row.content = {
                **row.content,
                "text": "Private link expired. Type Cart or Track to continue.",
            }
    transfers = (
        await session.scalars(
            select(Handoff)
            .join(Conversation)
            .where(
                *scope,
                Handoff.expires < now - timedelta(days=1),
                Handoff.checkout_key.is_(None),
            )
            .limit(100)
            .with_for_update(skip_locked=True)
        )
    ).all()
    for transfer in transfers:
        await session.delete(transfer)
    await session.commit()
    return len(rows) + len(transfers)
