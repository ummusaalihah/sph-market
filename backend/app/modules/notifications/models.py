from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    Uuid,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.db.mixins import TimestampMixin

EVENTS = (
    "batch_schedule_changed",
    "order_received",
    "payment_confirmed",
    "balance_payment_confirmed",
    "order_ready",
    "order_cancelled",
    "refund_confirmed",
    "moq_unsuccessful",
    "moq_rollover_confirmed",
)


class Notification(TimestampMixin, Base):
    __tablename__ = "notifications"
    __table_args__ = (
        Index("ix_notifications_order_id", "order_id"),
        Index("ix_notifications_work", "status", "next_retry_at"),
        CheckConstraint(
            "event_type IN ('batch_schedule_changed','order_received','payment_confirmed','balance_payment_confirmed','order_ready','order_cancelled','refund_confirmed','moq_unsuccessful','moq_rollover_confirmed')",
            name="ck_notifications_event",
        ),
        CheckConstraint(
            "status IN ('pending','processing','sent','delivered','read','failed')",
            name="ck_notifications_status",
        ),
        CheckConstraint("attempt_count >= 0", name="ck_notifications_attempt_count"),
    )

    id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), primary_key=True, default=uuid4
    )
    order_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("orders.id"))
    payment_id: Mapped[UUID | None] = mapped_column(ForeignKey("payments.id"))
    recipient_phone: Mapped[str] = mapped_column(String(16))
    event_type: Mapped[str] = mapped_column(String(50))
    template_name: Mapped[str] = mapped_column(String(150))
    template_language: Mapped[str] = mapped_column(String(10))
    payload: Mapped[dict] = mapped_column(JSONB)
    status: Mapped[str] = mapped_column(String(20), server_default=text("'pending'"))
    provider_message_id: Mapped[str | None] = mapped_column(String(255), unique=True)
    idempotency_key: Mapped[str] = mapped_column(String(150), unique=True)
    attempt_count: Mapped[int] = mapped_column(Integer, server_default=text("0"))
    last_error: Mapped[str | None] = mapped_column(Text)
    next_retry_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    processing_lease_until: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True)
    )
    requires_review: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    delivered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    read_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
