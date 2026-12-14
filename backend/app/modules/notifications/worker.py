import secrets
from datetime import UTC, datetime, timedelta
from uuid import UUID

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.customers.models import Customer
from app.modules.customers.schemas import normalize_phone
from app.modules.notifications.models import Notification
from app.modules.notifications.provider import (
    NotificationProvider,
    PermanentNotificationError,
    TransientNotificationError,
    UncertainNotificationError,
)
from app.modules.orders.models import Order


async def _lock_notification(session: AsyncSession, identifier: UUID) -> Notification:
    row = await session.scalar(select(Notification).where(Notification.id == identifier).with_for_update().execution_options(populate_existing=True))
    if row is None:
        raise RuntimeError("Notification disappeared during delivery")
    return row


async def process_notification_work(session: AsyncSession, provider: NotificationProvider, templates: dict[str, str] | None = None) -> int:
    now = datetime.now(UTC)
    record = await session.scalar(select(Notification).where(or_((Notification.status == "pending") & (Notification.next_retry_at <= now), (Notification.status == "processing") & (Notification.processing_lease_until <= now))).order_by(Notification.created_at, Notification.id).limit(1).with_for_update(skip_locked=True))
    if record is None:
        await session.rollback()
        return 0
    if record.status == "processing":
        record.status = "failed"
        record.requires_review = True
        record.last_error = "send_outcome_unknown_after_lease_expiry"
        record.processing_lease_until = None
        record.next_retry_at = None
        await session.commit()
        return 1
    order = await session.get(Order, record.order_id)
    customer = await session.get(Customer, order.customer_id) if order else None
    template = (templates or {}).get(record.event_type)
    if customer is None or customer.whatsapp_consent_at is None:
        record.status = "failed"
        record.requires_review = True
        record.last_error = "messaging_consent_missing"
        record.next_retry_at = None
        await session.commit()
        return 1
    try:
        if normalize_phone(record.recipient_phone) != customer.phone_number:
            raise ValueError
    except ValueError:
        record.status = "failed"
        record.requires_review = True
        record.last_error = "recipient_phone_invalid"
        record.next_retry_at = None
        await session.commit()
        return 1
    if provider.name == "disabled":
        record.status = "failed"
        record.requires_review = True
        record.last_error = "provider_not_configured"
        record.next_retry_at = None
        await session.commit()
        return 1
    if not template or template != record.template_name:
        record.status = "failed"
        record.requires_review = True
        record.last_error = "approved_template_missing"
        record.next_retry_at = None
        await session.commit()
        return 1
    if record.attempt_count >= 5:
        record.status = "failed"
        record.requires_review = True
        record.last_error = "attempt_limit_reached"
        record.next_retry_at = None
        await session.commit()
        return 1
    record.status = "processing"
    record.attempt_count += 1
    attempt = record.attempt_count
    record.processing_lease_until = now + timedelta(minutes=2)
    identifier, recipient, language, parameters = record.id, record.recipient_phone, record.template_language, record.payload["parameters"]
    await session.commit()
    try:
        result = await provider.send(recipient, template, language, parameters)
    except (TransientNotificationError, PermanentNotificationError, UncertainNotificationError) as exc:
        row = await _lock_notification(session, identifier)
        row.processing_lease_until = None
        if isinstance(exc, TransientNotificationError) and attempt < 5:
            delay = min(3600, 2 ** min(attempt, 10) + secrets.randbelow(5))
            if exc.retry_after:
                delay = max(delay, exc.retry_after)
            row.status = "pending"
            row.next_retry_at = datetime.now(UTC) + timedelta(seconds=delay)
            row.last_error = exc.code
        else:
            row.status = "failed"
            row.next_retry_at = None
            row.requires_review = isinstance(exc, (PermanentNotificationError, UncertainNotificationError))
            row.last_error = str(exc) if not isinstance(exc, UncertainNotificationError) else "send_outcome_unknown"
        await session.commit()
        return 1
    row = await _lock_notification(session, identifier)
    row.provider_message_id = result.message_id
    row.status = "sent"
    row.sent_at = datetime.now(UTC)
    row.processing_lease_until = None
    row.next_retry_at = None
    row.last_error = None
    await session.commit()
    return 1
