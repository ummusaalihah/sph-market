import secrets
from datetime import UTC, datetime, timedelta
from uuid import UUID

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.logging import unexpected_context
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
from app.modules.settings.models import BusinessSettings


async def _lock_notification(session: AsyncSession, identifier: UUID) -> Notification:
    row = await session.scalar(
        select(Notification)
        .where(Notification.id == identifier)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if row is None:
        raise RuntimeError("Notification disappeared during delivery")
    return row


async def process_notification_work(
    session: AsyncSession,
    provider: NotificationProvider,
    templates: dict[str, str] | None = None,
    *,
    config=None,
    amount_templates: list[str] | None = None,
) -> int:
    now = datetime.now(UTC)
    record = await session.scalar(
        select(Notification)
        .where(
            or_(
                (Notification.status == "pending")
                & (Notification.next_retry_at <= now),
                (Notification.status == "processing")
                & (Notification.processing_lease_until <= now),
            )
        )
        .order_by(Notification.created_at, Notification.id)
        .limit(1)
        .with_for_update(skip_locked=True)
    )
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
    settings = await session.get(BusinessSettings, 1)
    if settings and record.event_type in settings.messaging.get("paused_events", []):
        record.status = "failed"
        record.requires_review = True
        record.last_error = "paused_by_owner"
        record.next_retry_at = None
        await session.commit()
        return 1
    order = await session.get(Order, record.order_id)
    customer = await session.get(Customer, order.customer_id) if order else None
    template = (templates or {}).get(record.event_type)
    if (
        customer is None
        or customer.whatsapp_consent_at is None
        or order.messaging_allowed is False
    ):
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
    parameter_key = (
        "amount_parameters"
        if record.event_type in (amount_templates or [])
        else "parameters"
    )
    if (
        not template
        or template != record.template_name
        or parameter_key not in record.payload
    ):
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
    identifier, recipient, language, parameters = (
        record.id,
        record.recipient_phone,
        record.template_language,
        record.payload[parameter_key],
    )
    attach = config and record.event_type in config.whatsapp_document_templates
    payment_id, order_id = record.payment_id, record.order_id
    await session.commit()
    try:
        options = {}
        if attach:
            from app.modules.orders.receipt import ensure_pdf

            if not payment_id:
                raise PermanentNotificationError("receipt_not_linked")
            try:
                options["document"] = await ensure_pdf(
                    session, payment_id, config, order_id
                )
            except Exception as exc:
                await session.rollback()
                raise TransientNotificationError("receipt_unavailable") from exc
            allowed = await session.scalar(
                select(Customer.whatsapp_consent_at)
                .join(Order, Order.customer_id == Customer.id)
                .where(
                    Order.id == order_id,
                    Order.messaging_allowed.is_not(False),
                    Customer.phone_number == recipient,
                    Order.customer_phone == recipient,
                )
            )
            await session.commit()
            if not allowed:
                raise PermanentNotificationError("messaging_consent_missing")
        result = await provider.send(
            recipient, template, language, parameters, **options
        )
    except (
        TransientNotificationError,
        PermanentNotificationError,
        UncertainNotificationError,
    ) as exc:
        session.info["worker_error"] = unexpected_context(None, exc)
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
            row.requires_review = isinstance(
                exc, (PermanentNotificationError, UncertainNotificationError)
            )
            row.last_error = (
                str(exc)
                if not isinstance(exc, UncertainNotificationError)
                else "send_outcome_unknown"
            )
        await session.commit()
        return 1
    row = await _lock_notification(session, identifier)
    row.provider_message_id = result.message_id
    if config and provider.name == "mock" and config.whatsapp_simulator_enabled:
        from app.modules.whatsapp.tracking import capture_notification

        await capture_notification(session, row, config)
    row.status = "sent"
    row.sent_at = datetime.now(UTC)
    row.processing_lease_until = None
    row.next_retry_at = None
    row.last_error = None
    await session.commit()
    return 1
