from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import ConflictError, ResourceNotFoundError
from app.modules.audit.service import record_audit
from app.modules.notifications.models import EVENTS, Notification
from app.modules.orders.models import Order


async def queue_event(
    session: AsyncSession,
    order: Order,
    event_type: str,
    source_key: str,
    *,
    payment_id: UUID | None = None,
    template_name: str | None = None,
    template_language: str = "en_US",
    parameters: list[str] | None = None,
    amount_parameters: list[str] | None = None,
) -> Notification:
    if event_type not in EVENTS or not source_key or len(source_key) > 90:
        raise ValueError("Invalid notification event")
    key = f"{event_type}:{source_key}"
    await session.execute(
        text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"),
        {"key": "notification:" + key},
    )
    existing = await session.scalar(
        select(Notification).where(Notification.idempotency_key == key)
    )
    if existing is not None:
        return existing
    record = Notification(
        order_id=order.id,
        payment_id=payment_id,
        recipient_phone=order.customer_phone,
        event_type=event_type,
        template_name=template_name or event_type,
        template_language=template_language,
        payload={
            "parameters": parameters or [order.reference],
            **(
                {"amount_parameters": [order.reference, *amount_parameters]}
                if amount_parameters
                else {}
            ),
        },
        status="pending",
        idempotency_key=key,
        attempt_count=0,
        requires_review=False,
    )
    session.add(record)
    await session.flush()
    return record


async def retry_notification(
    session: AsyncSession, identifier: UUID, actor_id: UUID
) -> Notification:
    record = await session.scalar(
        select(Notification)
        .where(Notification.id == identifier)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if record is None:
        raise ResourceNotFoundError("Notification not found")
    if (
        record.status != "failed"
        or record.requires_review
        or record.provider_message_id
        or record.attempt_count >= 5
        or record.last_error == "manual_followup"
    ):
        raise ConflictError("Notification cannot be retried safely")
    record.status = "pending"
    record.next_retry_at = datetime.now(UTC)
    await record_audit(
        session,
        actor_type="user",
        actor_id=actor_id,
        action="notifications.retry",
        entity_type="notifications",
        entity_id=str(identifier),
        new_values={"status": "pending"},
    )
    await session.commit()
    return record


async def mark_manual_followup(
    session: AsyncSession, identifier: UUID, actor_id: UUID, reason: str
) -> Notification:
    if not reason.strip():
        raise ValueError("Reason is required")
    record = await session.scalar(
        select(Notification)
        .where(Notification.id == identifier)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if record is None:
        raise ResourceNotFoundError("Notification not found")
    if record.status in {"sent", "delivered", "read"}:
        raise ConflictError("Provider delivery already has evidence")
    record.status = "failed"
    record.requires_review = False
    record.last_error = "manual_followup"
    record.next_retry_at = None
    record.processing_lease_until = None
    await record_audit(
        session,
        actor_type="user",
        actor_id=actor_id,
        action="notifications.manual_followup",
        entity_type="notifications",
        entity_id=str(identifier),
        new_values={"reason": reason, "provider_delivered": False},
    )
    await session.commit()
    return record


async def resend_receipt(session, identifier, actor_id):
    from app.modules.customers.models import Customer
    from app.modules.payments.models import Payment

    payment = await session.scalar(
        select(Payment).where(Payment.id == identifier).with_for_update()
    )
    if (
        not payment
        or payment.status != "successful"
        or not payment.applied_at
        or not payment.verified_at
        or payment.applied_amount <= 0
    ):
        raise ResourceNotFoundError()
    order = await session.get(Order, payment.order_id)
    customer = await session.get(Customer, order.customer_id)
    if (
        not customer
        or not customer.whatsapp_consent_at
        or order.messaging_allowed is False
        or customer.phone_number != order.customer_phone
    ):
        raise ConflictError("WhatsApp permission or recipient does not match")
    previous = await session.scalar(
        select(Notification)
        .where(Notification.payment_id == identifier, Notification.order_id == order.id)
        .order_by(Notification.created_at.desc())
        .limit(1)
        .with_for_update()
    )
    if not previous or not (
        previous.status in ("delivered", "read")
        or (
            previous.status == "failed"
            and previous.last_error
            in (
                "provider_delivery_failed",
                "messaging_consent_missing",
                "approved_template_missing",
                "provider_not_configured",
            )
        )
    ):
        raise ConflictError("Check the original delivery outcome before resending")
    params = previous.payload.get("amount_parameters", [])
    queued = await queue_event(
        session,
        order,
        previous.event_type,
        "resend-" + str(previous.id),
        payment_id=identifier,
        amount_parameters=params[1:],
        template_language=previous.template_language,
    )
    await record_audit(
        session,
        actor_type="user",
        actor_id=actor_id,
        action="notifications.receipt_resend",
        entity_type="payments",
        entity_id=str(identifier),
        new_values={"notification_id": str(queued.id)},
    )
    await session.commit()
    return {"status": "queued"}
